# autonode: rule-based triage for silent sensor dropouts (simulated)

![status](https://img.shields.io/badge/data-simulated-f59e0b?style=flat-square) ![logic](https://img.shields.io/badge/logic-rule--based-64748b?style=flat-square) ![Jac](https://img.shields.io/badge/backend-Jac%200.11.2-38bdf8?style=flat-square) ![React](https://img.shields.io/badge/frontend-React%2019-61dafb?style=flat-square)

## Post-hackathon work (Nov 2026)

The hackathon build (Feb 2026) didn't run from a clean clone, and it showed invented numbers (fixed "confidence" scores, a "$ savings" counter, a scripted self-heal). I audited it ([AUDIT.md](AUDIT.md)) and shipped focused, smoke-tested PRs. As a result it installs with one command, every UI and API output is real pipeline output, and an evaluation harness measures the pipeline on labeled, simulated faults.

| PR | What changed |
|---|---|
| [#3](https://github.com/AniV729/Autonode/pull/3) | Repo hygiene (37,726 → 36 tracked files); restored Anish Nandamuri's missing backend modules; pinned jaclang 0.11.2 |
| [#4](https://github.com/AniV729/Autonode/pull/4) | One-command setup (`run.ps1` / `run.sh`); fixed a frontend compile error |
| [#5](https://github.com/AniV729/Autonode/pull/5) | Fixed the hardcoded clock and duplicate work orders; removed fabricated confidence and savings; UI shows only backend output; self-heal made reachable |
| [#6](https://github.com/AniV729/Autonode/pull/6) | Evaluation harness, plus a reroute bug it exposed |
| [#7](https://github.com/AniV729/Autonode/pull/7) | Docs: this README, [CHANGES.md](CHANGES.md) |

Follow-up fix: [#8](https://github.com/AniV729/Autonode/pull/8). Setup skipped the frontend install in older checkouts, and tests left faults in the shared graph.

**Key results** (every number with its command: [CHANGES.md](CHANGES.md); full eval: [eval/results.md](eval/results.md)):

| Metric | Hackathon version | Now |
|---|---|---|
| Setup from a clean clone | 10 commands, fails at step 6 | 1 command (setup 69 s) |
| API endpoints working | 0/11 | 11/11 |
| Healthy sensors flagged offline right after setup | 24/24 | 0/24 |
| Work orders for one fault over two pipeline runs | 2 | 1 |
| Regression checks for the audited bugs | 0/7 | 7/7 |
| Detection of injected faults *(simulated)* | not measured | 288/288 |
| False alarms on healthy sensors *(simulated)* | not measured | 0/72 controls · 0/6,624 during trials |
| Duplicate work orders on re-run *(simulated)* | not measured | 0/216 |
| Self-healed by reroute / work orders *(simulated)* | 0 possible | 72 / 216 |
| Latency, inject + full pipeline (one laptop) | not measured | p50 56 ms · p95 100 ms |

Single-fault diagnosis matches the injected cause in 288/288 trials, but that's by construction: the same team wrote the simulator and the rules. When an obstruction and a router overload hit the same router, the ordered rules misdiagnose the obstruction (3/6 fault instances), and the pipeline escalates it one cycle later.

### Limitations & what a real product would need

This is a prototype of a real workflow, not a product. A real deployment would need:

- **Device connectivity:** no real protocols are supported (MQTT, LoRaWAN, vendor cloud APIs). Healthy heartbeats are simulated, and `api_ingest` is a bare HTTP stub.
- **Authentication and tenancy:** any client that can reach the server can call every endpoint. There's one hardcoded site, with no users, roles or customers.
- **Durable state:** work orders and counters are in memory (lost on restart), and there's no acknowledge/close lifecycle or audit trail.
- **Validated thresholds:** 20 % battery, 85 % router load, −80 dBm, 60/120 s and 70 % are guesses, not fitted to data, and ordered rules can mask a second fault.
- **Real faults:** every result above comes from injected, simulated faults. Next steps would be replaying real telemetry, labeling real incidents, and measuring detection delay and false alarms on them.
- **A mainstream stack** for integrations and hiring. Jac is a niche hackathon framework.

## Problem

Silent sensor dropouts in warehouses (e.g. cold chain) create blind spots; manual diagnosis causes slow response and unnecessary site visits. autonode is a RULE-BASED triage workflow on SIMULATED, labeled faults: detect missed heartbeats -> classify likely cause -> self-heal via rerouting, or open ONE deduplicated work order.

**What it is:** a Jac graph model of one warehouse (4 zones, 4 routers, 24 sensors) and a pipeline of graph walkers that triage dropouts. The React dashboard shows the pipeline's real output, plus an evaluation harness that measures it.
**What it is not:** it is not deployed, has no real sensors or users, and uses no machine learning or LLM. Every number below comes from simulated faults.

## How the pipeline works

```mermaid
flowchart LR
    INJ["simulate_dropout<br/>(labeled fault: battery / obstruction /<br/>router_overload / hardware)"] --> HB
    PING["simulate_healthy_pings<br/>(stand-in for device heartbeats)"] --> HB
    ING["api_ingest<br/>(real device heartbeat)"] --> HB
    HB["HeartbeatMonitor<br/>last ping > 60 s: degraded<br/>> 120 s: offline"] -->|alerts| DZ["DeadZoneMapper<br/>list non-online sensors"]
    HB -->|each alert| RCA["RootCauseAnalyzer<br/>ordered rules, first match wins"]
    RCA -->|ROUTER_OVERLOAD| RR{"another router<br/>below 70% load?"}
    RR -->|yes| HEAL["ReroutingAgent<br/>reassign sensor (simulated)<br/>= self-healed, no work order"]
    RR -->|no| OPEN
    RCA -->|BATTERY_DEAD / PHYSICAL_OBSTRUCTION /<br/>HARDWARE_FAULT| OPEN{"work order already<br/>open for this sensor?"}
    OPEN -->|no| WO["DispatchAgent<br/>ONE work order<br/>(+ Slack/email if configured)"]
    OPEN -->|yes| DUP["suppressed duplicate"]
```

Diagnosis rules (`backend/main.jac`, `RootCauseAnalyzer`), checked in order with hand-chosen thresholds:

| # | Rule | Cause | Action |
|---|---|---|---|
| 1 | battery < 20 % | `BATTERY_DEAD` | work order |
| 2 | assigned router load > 85 % | `ROUTER_OVERLOAD` | reroute to the least-loaded other router if it is < 70 %, else work order |
| 3 | RSSI < −80 dBm | `PHYSICAL_OBSTRUCTION` | work order |
| 4 | none of the above | `HARDWARE_FAULT` | work order |

The diagnosis reports *which rule fired*. There is no confidence score. An earlier version showed fixed per-rule numbers presented as confidence, and these were removed.

## Quickstart

Requirements: Python 3.11+ and Node.js 18+.

```powershell
.\run.ps1            # Windows: first run installs everything, then starts both servers
```
```bash
./run.sh             # macOS / Linux / Git Bash
```

The backend runs at `http://localhost:8000` and the dashboard at `http://localhost:3000`. In the dashboard, pick a sensor and a fault type, then click **Simulate fault**.

| Command | What it does |
|---|---|
| `.\run.ps1 -SetupOnly` / `./run.sh --setup-only` | create `backend/.venv` (pinned `jaclang==0.11.2`) and `npm ci` |
| `.\run.ps1 -Smoke` / `./run.sh --smoke` | call all 11 API endpoints against a fresh graph |
| `backend/.venv/Scripts/python tests/regression_test.py` | 7 regression checks for the bugs listed in `CHANGES.md` |
| `backend/.venv/Scripts/python eval/run_eval.py` | full evaluation → `eval/results.md` |
| `cd frontend && npx react-scripts test --watchAll=false` | frontend tests |

(On macOS/Linux use `backend/.venv/bin/python`.) Stop the app before running the test and eval scripts. They rebuild the saved graph in `backend/.jac/data` and reset it when they finish.

## API

All endpoints are `POST /walker/<name>` with a JSON body. Responses look like `{"ok": true, "data": {"reports": [...]}}`, and the endpoint's own summary is the **last** report. Jac returns HTTP 200 even when a walker fails, so check `data.error`.

| Endpoint | Body (defaults) | Purpose |
|---|---|---|
| `api_setup` | `{}` | build the simulated warehouse graph (no-op if it exists) |
| `api_state` | `{}` | zones, routers, sensors (incl. `injected_fault` label and `open_work_order`) |
| `api_simulate_dropout` | `{"sensor_id": "SEN-042", "failure_mode": "obstruction", "auto_run": true}` | inject a labeled fault (`battery`, `obstruction`, `router_overload`, `hardware`); runs the pipeline if `auto_run` |
| `api_run_pipeline` | `{"source": "manual"}` | heartbeat → dead-zone map → diagnosis → reroute or work order |
| `api_heartbeat` | `{}` | heartbeat scan only |
| `api_ingest` | `{"sensor_id", "battery", "rssi", "status", "last_ping", "auto_run": true}` | record a real device heartbeat (clears simulated fault; closes the work order if healthy) |
| `api_diagnose` | `{"sensor_id": "SEN-042"}` | diagnosis for one sensor |
| `api_dispatch` | `{"sensor_id": "SEN-042"}` | open a work order manually (also deduplicated) |
| `api_business_metrics` | `{}` | counters: events, incidents, reroutes, work orders, duplicates suppressed |
| `api_notification_health` | `{}` | whether Slack / SMTP env vars are set |
| `api_reset` | `{"reset_metrics": false}` | restore all sensors and routers to seeded values |

Optional notification settings are in `backend/.env.example`. They're read from the process environment.

## Results

From `python eval/run_eval.py --repeats 3` at commit `6eb09831` (full report: [eval/results.md](eval/results.md)). **All faults are simulated.**

| Metric (simulated, labeled faults) | Result |
|---|---|
| Detected: injected sensor raised an alert | 288/288 trials (24/24 sensors) |
| Diagnosis matches injected cause, single faults | 288/288 *(expected by construction; see note)* |
| Self-healed by reroute / work orders opened | 72 / 216 |
| Duplicate work orders when the pipeline re-runs on an open fault | 0 across 216 |
| False alarms on healthy sensors | 0 / 72 sensor-checks (controls) · 0 / 6,624 (during fault trials) |
| Multi-fault: obstruction + router overload on the same router (M1) | diagnosis 3/6; the masked fault is escalated one run later |
| Latency, inject + full pipeline (local HTTP round trip) | p50 56 ms · p95 100 ms (one laptop; varied 22–56 ms p50 across runs) |

**Note.** The same people wrote the simulator and the rules, so 100% single-fault agreement shows the two are consistent, not that the rules work on real failures. The multi-fault rows are more informative. Before/after numbers for the hackathon version are in [CHANGES.md](CHANGES.md).

## Technical limitations

- **Simulated data only.** One synthetic warehouse, no real devices, no field validation.
- **Circular evaluation.** The fault injector and the rules were written together, so single-fault agreement shows consistency, not accuracy on real failures. Multi-fault scenarios show where the rules break down.
- **Rule-based.** Thresholds (20 %, 85 %, −80 dBm, 60/120 s, 70 %) are hand-picked, not learned or calibrated. Rules are checked in order, so one fault can mask another.
- **Rerouting is a simulated reassignment.** It ignores geography and radio range: any router counts as an alternative.
- **Healthy heartbeats are simulated** for every sensor without an injected fault. A real deployment would rely on `api_ingest`.
- **In-memory counters** (`automation_runtime.py`) reset when the server restarts. Work orders are only sent if Slack/SMTP is configured.
- `run.sh` was verified in Git Bash on Windows, not on macOS/Linux.

## Future work

- Replay real or public sensor telemetry (heartbeat gaps, RSSI, battery curves) instead of injected faults, and measure detection delay and false alarms on it.
- Label a sample of real incidents and compare the rules against them; consider an optional LLM/ML classifier only once there is ground truth to evaluate it against.
- Geography-aware rerouting (radio range, hop count) and a work-order lifecycle (acknowledge / close).
- Persist work orders and metrics; CI that runs the smoke, regression and eval scripts.

## Project structure

```
backend/
  main.jac               graph nodes + pipeline walkers (rules, reroute, dedup, simulator)
  server.jac             REST endpoints (walker:pub api_*)
  automation_runtime.py  in-memory counters, work-order history   (Anish Nandamuri)
  notify.py              Slack / SMTP work-order notifications    (Anish Nandamuri)
  requirements.txt       jaclang==0.11.2
frontend/src/App.js      React dashboard (map, pipeline feed, work orders)
tests/                   smoke_test.py, regression_test.py
eval/                    run_eval.py, results.md, results.json
run.ps1, run.sh          one-command setup and run
AUDIT.md, CHANGES.md     audit of the hackathon version; before/after evidence
```

## Credits

Built at the Jaseci Hackathon (Feb 27–28, 2026) by **Anirudh (AniV729)**, **Anish Nandamuri**, and **Pedro Almeida**. See [AUTHORSHIP.md](AUTHORSHIP.md) for git-level contribution facts.
`automation_runtime.py`, `notify.py`, and the work-order data structure were written by Anish Nandamuri on the `anish` branch and restored to `main` in #3.

No license has been chosen yet. That needs agreement from all three contributors.
