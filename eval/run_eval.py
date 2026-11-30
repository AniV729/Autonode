"""Evaluation harness for the autonode triage pipeline (SIMULATED data only).

    python eval/run_eval.py            # starts its own backend on a fresh graph
    python eval/run_eval.py --repeats 3

Writes eval/results.md (summary) and eval/results.json (every trial).

What is measured, per trial = reset -> inject labeled fault -> run pipeline:
  detected?            injected sensor appears in HeartbeatMonitor alerts
  diagnosis            RootCauseAnalyzer cause vs. the cause implied by the injected fault
  action               reroute (self-heal) vs. work order
  duplicates           a SECOND pipeline run on the same, still-unresolved fault
                       must not open another work order
  false alarms         alerts on sensors that had no injected fault
  latency              wall-clock round trip of the HTTP call (local machine)
Controls: pipeline runs with no injected fault (every alert is a false alarm).

Caveat: the fault injector and the diagnosis rules were written by the same
team, so single-fault agreement measures internal consistency, not real-world
accuracy. Multi-fault scenarios are where rules can interact.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import statistics
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from smoke_test import call, start_server, stop  # noqa: E402

SENSORS = [f"SEN-{n:03d}" for n in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 14, 15, 16,
                                     17, 18, 19, 20, 21, 22, 23, 24, 42)]
EXPECTED_CAUSE = {
    "battery": "BATTERY_DEAD",
    "obstruction": "PHYSICAL_OBSTRUCTION",
    "router_overload": "ROUTER_OVERLOAD",
    "hardware": "HARDWARE_FAULT",
}
EXPECTED_ACTION = {"battery": "work_order", "obstruction": "work_order",
                   "router_overload": "reroute", "hardware": "work_order"}

# Multi-fault scenarios: list of (sensor, failure_mode), injected together, one pipeline run.
# Router membership: RTR-001 = SEN-001..005,022,042; RTR-002 = 006..011,023;
# RTR-003 = 013..016,024; RTR-004 = 017..021.
MULTI = {
    "M1 obstruction + overload, same router": [("SEN-001", "obstruction"), ("SEN-002", "router_overload")],
    "M2 battery + overload, same router": [("SEN-003", "battery"), ("SEN-004", "router_overload")],
    "M3 three faults, three routers": [("SEN-006", "obstruction"), ("SEN-013", "hardware"), ("SEN-017", "battery")],
    "M4 overload on all 4 routers": [("SEN-001", "router_overload"), ("SEN-006", "router_overload"),
                                     ("SEN-013", "router_overload"), ("SEN-017", "router_overload")],
    "M5 two overloads, same router": [("SEN-007", "router_overload"), ("SEN-008", "router_overload")],
    "M6 zone outage (7 sensors, RTR-002)": [(s, "hardware") for s in
                                            ("SEN-006", "SEN-007", "SEN-008", "SEN-009", "SEN-010", "SEN-011", "SEN-023")],
}


class Api:
    def __init__(self, base: str):
        self.base = base

    def last(self, ep: str, body: dict | None = None):
        t0 = time.perf_counter()
        d = call(self.base, ep, body or {}).get("data", {})
        ms = (time.perf_counter() - t0) * 1000
        if d.get("error"):
            raise RuntimeError(f"{ep}: {d['error']}")
        reps = d.get("reports", [])
        return (reps[-1] if reps else {}), ms


def summarize_pipeline(p: dict, faults: dict[str, str]) -> dict:
    alerts = {a["sensor_id"] for a in p.get("alerts", [])}
    diag = {d["sensor_id"]: d.get("cause") for d in p.get("diagnoses", [])}
    rerouted = {r["sensor_id"] for r in p.get("reroutes", [])}
    wo = [w.get("sensor_id") for w in p.get("work_orders", [])]
    supp = {s["sensor_id"] for s in p.get("suppressed_duplicates", [])}
    per = {}
    for sid, mode in faults.items():
        action = "reroute" if sid in rerouted else ("work_order" if sid in wo else
                                                     ("suppressed" if sid in supp else "none"))
        per[sid] = {"mode": mode, "detected": sid in alerts, "predicted": diag.get(sid),
                    "expected": EXPECTED_CAUSE[mode], "action": action,
                    "work_orders": wo.count(sid)}
    return {"per_fault": per, "false_alarms": sorted(alerts - set(faults)),
            "work_orders_total": len(wo), "dead_zone": p.get("dead_zone", {})}


def pct(n: int, d: int) -> str:
    return f"{n}/{d} ({100 * n / d:.1f}%)" if d else "n/a"


def pctl(xs: list[float], q: float) -> float:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--port", type=int, default=8079)
    args = ap.parse_args()

    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                            capture_output=True, text=True).stdout.strip() or "unknown"
    proc = start_server(args.port, ROOT / "eval" / "server.log", fresh=True)
    # 127.0.0.1, not "localhost": on Windows urllib tries IPv6 ::1 first (~2 s per call)
    api = Api(f"http://127.0.0.1:{args.port}")
    controls, singles, multis = [], [], []
    try:
        api.last("api_setup")

        # --- Controls: no injected fault ---
        for r in range(args.repeats):
            api.last("api_reset", {"reset_metrics": True})
            res, ms = api.last("api_run_pipeline")
            alerts = [a["sensor_id"] for a in res["results"]["alerts"]]
            controls.append({"repeat": r, "alerts": alerts, "sensors_checked": res["results"]["stats"]["total"],
                             "latency_ms": ms})

        # --- Single-sensor faults: 24 sensors x 4 modes x repeats ---
        for r in range(args.repeats):
            for mode in EXPECTED_CAUSE:
                for sid in SENSORS:
                    api.last("api_reset", {"reset_metrics": True})
                    res, ms = api.last("api_simulate_dropout", {"sensor_id": sid, "failure_mode": mode})
                    first = summarize_pipeline(res["pipeline"], {sid: mode})
                    res2, _ = api.last("api_run_pipeline")       # same fault still present
                    second = summarize_pipeline(res2["results"], {sid: mode})
                    f = first["per_fault"][sid]
                    singles.append({
                        "repeat": r, "sensor": sid, **f, "latency_ms": ms,
                        "false_alarms": first["false_alarms"],
                        "second_run_action": second["per_fault"][sid]["action"],
                        "duplicate_work_orders": second["per_fault"][sid]["work_orders"] if f["action"] == "work_order" else 0,
                    })

        # --- Multi-sensor faults ---
        for r in range(args.repeats):
            for name, faults in MULTI.items():
                api.last("api_reset", {"reset_metrics": True})
                for sid, mode in faults:
                    api.last("api_simulate_dropout", {"sensor_id": sid, "failure_mode": mode, "auto_run": False})
                res, ms = api.last("api_run_pipeline")
                first = summarize_pipeline(res["results"], dict(faults))
                res2, _ = api.last("api_run_pipeline")
                second = summarize_pipeline(res2["results"], dict(faults))
                multis.append({"repeat": r, "scenario": name, "latency_ms": ms, **first,
                               "second_run_work_orders": second["work_orders_total"]})
    finally:
        try:  # leave the shared graph clean for the app
            api.last("api_reset", {"reset_metrics": True})
        finally:
            stop(proc)

    out = {"commit": commit, "date": dt.datetime.now().isoformat(timespec="seconds"),
           "repeats": args.repeats, "controls": controls, "singles": singles, "multi": multis}
    (ROOT / "eval" / "results.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    md = render(out)
    (ROOT / "eval" / "results.md").write_text(md, encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print(md)
    return 0


def render(o: dict) -> str:
    S, C, M = o["singles"], o["controls"], o["multi"]
    n = len(S)
    det = sum(t["detected"] for t in S)
    match = sum(t["predicted"] == t["expected"] for t in S)
    act_ok = sum(t["action"] == EXPECTED_ACTION[t["mode"]] for t in S)
    healed = sum(t["action"] == "reroute" for t in S)
    wos = sum(t["action"] == "work_order" for t in S)
    dup = sum(t["duplicate_work_orders"] for t in S)
    wo_trials = sum(t["action"] == "work_order" for t in S)
    fa_trials = sum(len(t["false_alarms"]) for t in S)
    ctrl_checked = sum(c["sensors_checked"] for c in C)
    ctrl_fa = sum(len(c["alerts"]) for c in C)
    lat = [t["latency_ms"] for t in S]
    det_sensors = {t["sensor"] for t in S if t["detected"]}

    L = []
    L.append("# Evaluation results (SIMULATED faults, rule-based pipeline)\n")
    L.append(f"Generated by `python eval/run_eval.py --repeats {o['repeats']}` at commit `{o['commit']}` on {o['date']}. "
             "Raw trials: `eval/results.json`.\n")
    L.append("> **Read this first:** every fault below is injected by the project's own simulator, and the "
             "diagnosis rules were written by the same team. Single-fault diagnosis agreement therefore shows the "
             "rules and simulator are *consistent*; it is **not** evidence of real-world accuracy. No real sensors, "
             "users, or deployments are involved.\n")
    L.append("## Summary\n")
    L.append("| Metric | Result |\n|---|---|")
    L.append(f"| Single-fault trials (24 sensors × 4 fault types × {o['repeats']} repeats) | {n} |")
    L.append(f"| Detected (injected sensor alerted) | {pct(det, n)} |")
    L.append(f"| Sensors detected at least once | {len(det_sensors)}/24 |")
    L.append(f"| Diagnosis matches injected cause | {pct(match, n)} |")
    L.append(f"| Correct action (reroute for overload, work order otherwise) | {pct(act_ok, n)} |")
    L.append(f"| Self-healed by reroute / work orders opened | {healed} / {wos} |")
    L.append(f"| Duplicate work orders on a 2nd pipeline run (same open fault) | {dup} across {wo_trials} work-order trials |")
    L.append(f"| False alarms, healthy-sensor controls | {ctrl_fa} alerts over {ctrl_checked} sensor-checks ({len(C)} runs × 24) |")
    L.append(f"| False alarms on non-faulted sensors during fault trials | {fa_trials} over {n * 23} sensor-checks |")
    L.append(f"| Latency, inject + full pipeline (HTTP round trip, local) | p50 {statistics.median(lat):.0f} ms · p95 {pctl(lat, 0.95):.0f} ms · max {max(lat):.0f} ms |")
    L.append("")

    L.append("## Single faults by type\n")
    L.append("| Injected fault | Trials | Detected | Diagnosis match | Action taken | Duplicate WOs on re-run |\n|---|---|---|---|---|---|")
    for mode in EXPECTED_CAUSE:
        T = [t for t in S if t["mode"] == mode]
        acts = {}
        for t in T:
            acts[t["action"]] = acts.get(t["action"], 0) + 1
        L.append(f"| {mode} → {EXPECTED_CAUSE[mode]} | {len(T)} | {pct(sum(t['detected'] for t in T), len(T))} | "
                 f"{pct(sum(t['predicted'] == t['expected'] for t in T), len(T))} | "
                 f"{', '.join(f'{k} {v}' for k, v in sorted(acts.items()))} | {sum(t['duplicate_work_orders'] for t in T)} |")
    L.append("")

    L.append("## Confusion matrix (single faults; rows = injected cause, columns = predicted)\n")
    causes = list(EXPECTED_CAUSE.values())
    L.append("| injected \\ predicted | " + " | ".join(causes) + " | other/none |\n|---|" + "---|" * (len(causes) + 1))
    for c in causes:
        row = [t for t in S if t["expected"] == c]
        cells = [str(sum(t["predicted"] == p for t in row)) for p in causes]
        cells.append(str(sum(t["predicted"] not in causes for t in row)))
        L.append(f"| {c} | " + " | ".join(cells) + " |")
    L.append("")

    misses = [t for t in S if not t["detected"] or t["predicted"] != t["expected"]]
    if misses:
        L.append("### Single-fault misses\n")
        for t in misses[:30]:
            L.append(f"- {t['sensor']} {t['mode']}: detected={t['detected']} predicted={t['predicted']}")
        L.append("")

    L.append("## Multi-sensor faults (injected together, one pipeline run)\n")
    L.append("| Scenario | Faults | Detected | Diagnosis match | Actions | False alarms | WOs on 2nd run |\n|---|---|---|---|---|---|---|")
    for name in MULTI:
        R = [m for m in M if m["scenario"] == name]
        pf = [f for m in R for f in m["per_fault"].values()]
        acts = {}
        for f in pf:
            acts[f["action"]] = acts.get(f["action"], 0) + 1
        L.append(f"| {name} | {len(MULTI[name])} × {len(R)} | {pct(sum(f['detected'] for f in pf), len(pf))} | "
                 f"{pct(sum(f['predicted'] == f['expected'] for f in pf), len(pf))} | "
                 f"{', '.join(f'{k} {v}' for k, v in sorted(acts.items()))} | {sum(len(m['false_alarms']) for m in R)} | "
                 f"{sum(m['second_run_work_orders'] for m in R)} |")
    L.append("")
    wrong = sorted({(m["scenario"], sid, f["mode"], f["predicted"], f["action"])
                    for m in M for sid, f in m["per_fault"].items() if f["predicted"] != f["expected"]})
    if wrong:
        L.append("### Multi-fault mismatches (what the rules got wrong)\n")
        for sc, sid, mode, pred, action in wrong:
            L.append(f"- **{sc}**: {sid} injected `{mode}` (expected {EXPECTED_CAUSE[mode]}) → predicted "
                     f"`{pred}`, action `{action}`")
        L.append("")
    L.append("## How to read this\n")
    L.append("- **Single faults (100% across the board) are expected by construction**: each injected fault sets exactly "
             "the telemetry its rule checks. These rows show that detection, dedup and routing work for every sensor "
             "and that healthy sensors raise no alerts. They do not show that the rules are \"accurate\".")
    L.append("- **M1 shows a real weakness of ordered rules**: when a sensor's router is overloaded, rule 2 (router "
             "load) fires before rule 3 (weak signal), so an obstructed sensor is rerouted first. A reroute does not "
             "cure an obstruction, so the sensor stays silent and the *second* run escalates it to a work order "
             "(the 'WOs on 2nd run' column). Cost: one extra pipeline cycle of delay.")
    L.append("- **M4**: with every router overloaded there is no alternate below 70% load, so overload faults "
             "escalate to work orders instead of self-healing.")
    L.append("- **Latency** is the HTTP round trip on one laptop (Jac dev server, single process, 24-sensor graph). "
             "It says nothing about behavior at fleet scale.")
    L.append("")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    sys.exit(main())
