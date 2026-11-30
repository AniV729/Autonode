"""Regression checks for the bugs found in AUDIT.md. Starts its own backend.

    python tests/regression_test.py

Prints PASS/FAIL per check with the measured value; exit 0 only if all pass.
"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from smoke_test import ROOT, call, start_server, stop

PORT = 8078


def reports(base, ep, body=None):
    d = call(base, ep, body or {}).get("data", {})
    if d.get("error"):
        raise RuntimeError(f"{ep}: {d['error']}")
    return d.get("reports", [])


def last(base, ep, body=None):
    r = reports(base, ep, body)
    return r[-1] if r else {}


def wo_count(summary):
    p = summary.get("pipeline") or summary.get("results") or {}
    return len(p.get("work_orders", []))


def main() -> int:
    proc = start_server(PORT, ROOT / "tests" / "regression_server.log", fresh=True)
    base = f"http://127.0.0.1:{PORT}"
    results = []

    def check(name, fn):
        try:
            ok, measured = fn()
        except Exception as exc:
            ok, measured = False, f"error: {str(exc)[:80]}"
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  {name:55s} measured: {measured}")

    try:
        reports(base, "api_setup")

        def r1():  # fresh graph, no reset
            hb = last(base, "api_heartbeat")
            return hb["total"] == 0, f"{hb['total']}/24 sensors flagged right after setup"
        check("R1 no false alarms right after setup", r1)

        def r2():
            reports(base, "api_reset", {"reset_metrics": True})
            s = last(base, "api_ingest", {"sensor_id": "SEN-001", "battery": 90, "rssi": -50})
            flagged = [a["sensor_id"] for a in s["pipeline"]["alerts"]]
            return "SEN-001" not in flagged, f"alerts after healthy ping: {flagged}"
        check("R2 healthy real-time ping is not flagged", r2)

        def r3():
            reports(base, "api_reset", {"reset_metrics": True})
            a = last(base, "api_simulate_dropout", {"sensor_id": "SEN-042"})
            b = last(base, "api_run_pipeline")
            n = wo_count(a) + wo_count(b)
            return n == 1, f"{n} work orders for 1 fault over 2 pipeline runs"
        check("R3 one fault -> exactly one work order (dedup)", r3)

        def r4():
            m = last(base, "api_business_metrics")
            return "estimated_savings_usd" not in m, f"estimated_savings_usd={m.get('estimated_savings_usd', 'absent')}"
        check("R4 no invented savings metric", r4)

        def r5():
            reports(base, "api_reset", {"reset_metrics": True})
            reports(base, "api_simulate_dropout", {"sensor_id": "SEN-042", "auto_run": False})
            d = last(base, "api_diagnose", {"sensor_id": "SEN-042"})
            return "confidence" not in d and bool(d.get("rule")), f"confidence={d.get('confidence', 'absent')} rule={d.get('rule')!r}"
        check("R5 no fabricated 'confidence'; rule that fired is reported", r5)

        def r6():
            reports(base, "api_reset", {"reset_metrics": True})
            s = last(base, "api_simulate_dropout", {"sensor_id": "SEN-007", "failure_mode": "router_overload"})
            p = s["pipeline"]
            return bool(p["reroutes"]) and not p["work_orders"], \
                f"reroutes={len(p['reroutes'])} work_orders={len(p['work_orders'])}"
        check("R6 self-heal (reroute) path is reachable", r6)

        def r7():
            reports(base, "api_reset", {"reset_metrics": True})
            s = last(base, "api_simulate_dropout", {"sensor_id": "SEN-005", "failure_mode": "battery"})
            causes = [d.get("cause") for d in s["pipeline"]["diagnoses"]]
            return causes == ["BATTERY_DEAD"], f"diagnoses={causes}"
        check("R7 diagnosis follows telemetry (battery fault)", r7)
    finally:
        try:  # leave the shared graph clean for the app
            reports(base, "api_reset", {"reset_metrics": True})
        finally:
            stop(proc)
    print(f"\nREGRESSION: {sum(results)}/{len(results)} checks pass")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
