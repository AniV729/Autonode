# autonode

Rule-based triage for silent sensor dropouts in warehouses.

🥉 **3rd place, Velric x The Foundry Hackathon**

![data](https://img.shields.io/badge/data-simulated-f59e0b?style=flat-square) ![logic](https://img.shields.io/badge/logic-rule--based-64748b?style=flat-square) ![Jac](https://img.shields.io/badge/backend-Jac%200.11.2-38bdf8?style=flat-square) ![React](https://img.shields.io/badge/frontend-React%2019-61dafb?style=flat-square)

## The problem

Warehouses rely on wireless sensors: cold-storage temperature, gas detectors, vibration monitors, asset trackers. When one silently stops reporting, nobody notices until something goes wrong, like a spoiled cold-chain lot or a missed gas reading. Even then, someone has to work out *why* it went quiet (dead battery, something blocking the signal, an overloaded router, broken hardware) before deciding whether to send a technician. That's slow, manual, and leads to site visits that weren't needed.

## What autonode does

autonode models a warehouse as a graph (4 zones, 4 routers, 24 sensors) and runs a triage pipeline over it:

1. **Detect** sensors that have missed their heartbeat.
2. **Diagnose** the likely cause from battery level, signal strength and router load.
3. **Self-heal** network problems by moving the sensor to a less-loaded router,
4. **or open one work order** for anything that needs a person, never a duplicate for the same sensor.

A live dashboard shows the warehouse map, each pipeline step as it happens, and open work orders. Sensor faults are simulated, so you can trigger any failure type on any sensor and watch how the pipeline responds.

## How it works

```mermaid
flowchart LR
    SIM["Simulated fault<br/>(battery / obstruction /<br/>router overload / hardware)"] --> HB
    DEV["Device heartbeats<br/>(simulated, or real via api_ingest)"] --> HB
    HB["HeartbeatMonitor<br/>no ping for 60 s: degraded<br/>120 s: offline"] -->|alerts| DZ["DeadZoneMapper<br/>which sensors are down"]
    HB -->|each alert| RCA["RootCauseAnalyzer<br/>ordered rules"]
    RCA -->|router overload| RR{"another router<br/>under 70% load?"}
    RR -->|yes| HEAL["ReroutingAgent<br/>move sensor: self-healed"]
    RR -->|no| OPEN
    RCA -->|battery / obstruction /<br/>hardware| OPEN{"work order already<br/>open for this sensor?"}
    OPEN -->|no| WO["DispatchAgent<br/>open one work order<br/>(Slack/email if configured)"]
    OPEN -->|yes| DUP["skip duplicate"]
```

Each component is a Jac walker that traverses the warehouse graph (`backend/main.jac`). The diagnosis checks these rules in order, and the first match wins:

| # | Rule | Cause | Action |
|---|---|---|---|
| 1 | battery < 20 % | `BATTERY_DEAD` | work order |
| 2 | assigned router load > 85 % | `ROUTER_OVERLOAD` | reroute to the least-loaded other router if it's under 70 %, otherwise work order |
| 3 | signal (RSSI) < −80 dBm | `PHYSICAL_OBSTRUCTION` | work order |
| 4 | none of the above | `HARDWARE_FAULT` | work order |

Every diagnosis says which rule fired, so the reasoning is always visible.

## Getting started

You need Python 3.11+ and Node.js 18+. From the repo root:

```powershell
.\run.ps1            # Windows
```
```bash
./run.sh             # macOS / Linux / Git Bash
```

The first run installs everything (a Python venv with `jaclang==0.11.2`, plus the frontend packages), then starts the backend at `http://localhost:8000` and the dashboard at `http://localhost:3000`. Press Ctrl+C to stop both.

Other options: `-SetupOnly` / `--setup-only` installs without starting, and `-BackendOnly` / `--backend-only` starts just the API.

## Using the dashboard

1. Open `http://localhost:3000` and wait for the **● LIVE JAC BACKEND** badge.
2. Pick a sensor and a fault type, then click **Simulate fault**.
3. Watch the feed: the missed heartbeat, the diagnosis and the rule behind it, then either a reroute or a new work order card.
4. Simulate the same fault again: the duplicate is skipped, not re-dispatched.
5. Click a sensor on the map to see its battery, signal, router and any open work order.
6. Click **Reset All Sensors** to start over.

Try **Router overload** to see a self-heal, and **Dead battery** or **Obstruction** to see a work order.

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
