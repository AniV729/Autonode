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

Every endpoint is `POST /walker/<name>` with a JSON body. Responses look like `{"ok": true, "data": {"reports": [...]}}`, and the endpoint's own result is the **last** item in `reports`. Errors come back in `data.error`.

| Endpoint | Body (defaults) | What it does |
|---|---|---|
| `api_setup` | `{}` | build the warehouse graph (no-op if it already exists) |
| `api_state` | `{}` | zones, routers and sensors with their current status |
| `api_simulate_dropout` | `{"sensor_id": "SEN-042", "failure_mode": "obstruction", "auto_run": true}` | inject a fault (`battery`, `obstruction`, `router_overload`, `hardware`) and run the pipeline |
| `api_run_pipeline` | `{}` | detect → diagnose → reroute or open a work order |
| `api_heartbeat` | `{}` | heartbeat scan only |
| `api_ingest` | `{"sensor_id", "battery", "rssi", "status", "last_ping", "auto_run": true}` | record a heartbeat from a device |
| `api_diagnose` | `{"sensor_id": "SEN-042"}` | diagnose one sensor |
| `api_dispatch` | `{"sensor_id": "SEN-042"}` | open a work order manually (skipped if one is already open) |
| `api_business_metrics` | `{}` | counts of events, incidents, reroutes, work orders, skipped duplicates |
| `api_notification_health` | `{}` | whether Slack / email alerts are configured |
| `api_reset` | `{"reset_metrics": false}` | restore every sensor and router |

To send work orders to Slack or email, set the variables listed in `backend/.env.example` in your environment.

## Testing

```powershell
.\run.ps1 -Smoke                                        # calls every API endpoint
backend\.venv\Scripts\python tests\regression_test.py   # pipeline behavior checks
backend\.venv\Scripts\python eval\run_eval.py           # runs simulated faults on every sensor -> eval\results.md
cd frontend; npx react-scripts test --watchAll=false    # dashboard tests
```

On macOS/Linux, use `./run.sh --smoke` and `backend/.venv/bin/python`. Stop the app before running these, because they rebuild the saved graph.

## Notes

- Sensor data and faults are simulated: one synthetic warehouse, no physical devices.
- The diagnosis is rule-based, with fixed thresholds (20 % battery, 85 % router load, −80 dBm, 60/120 s heartbeat). No machine learning is involved.
- Rerouting reassigns the sensor inside the model; it doesn't account for physical radio range.
- Counters and work-order history are kept in memory and reset when the backend restarts.

## Project structure

```
backend/
  main.jac               graph model + pipeline walkers
  server.jac             REST API (walker:pub api_*)
  automation_runtime.py  counters and work-order history
  notify.py              Slack / email work-order alerts
frontend/src/App.js      React dashboard
tests/                   smoke and regression tests
eval/                    simulated-fault evaluation
run.ps1, run.sh          one-command setup and run
```

## Team

autonode was developed by **Anirudh Venkat**, **Pedro Almeida**, and **Anish Nandamuri**. It won 3rd place at the Velric x The Foundry Hackathon.
