# Autonode Audit (Step 1, nothing changed yet)

> **Correction (after the audit):** the endpoint baseline below ("1/12") came from a partial probe. Measured later with `tests/smoke_test.py`: **0/11** endpoints on original `main` (server fails to import), **4/11** with the missing modules restored and no syntax fix. See [CHANGES.md](CHANGES.md) for all before/after numbers and the fixes that shipped.

Audited commit: `ed769f18` on `main`, 2026-11-29. Machine: Windows 11, Python 3.13.1, Node 24.13.1.
All runs were done in a fresh clone at `C:\Users\aniru\autonode_audit\clean`, never in the working repo.

## a. Clean-clone run, following the README exactly

| # | README command | Result |
|---|---|---|
| 0 | `git clone` | OK: 1m00s, `.git` is 57 MB (vendored `node_modules`) |
| 1 | `pip install jaclang jac-cloud` (prereq) | Installs **jaclang 0.9.0** + jac-cloud 0.2.11. README badge says 0.11.2 |
| 2–5 | `cd backend`, `python -m venv .venv`, activate, `pip install jaclang jac-cloud` | OK (2m07s) |
| 6 | `jac create .` | **FAIL**: `ModuleNotFoundError: No module named 'sniffio'` (inside jac_cloud) |
| 7 | `jac start server.jac` | **FAIL**: same error |
| 8–10 | `cd ..`, `npm install`, `npm start` | **FAIL**: `ENOENT: Could not read package.json`. There is no package.json at the root (the app lives in `frontend/`) |

**Manual setup steps:** 10 commands across 2 terminals. **First failure: step 6.** The demo flow does not work from a clean clone.

Alternative paths I tried, to isolate the cause:

- `pip install -r backend/requirements.txt` (unpinned) → **jaclang 0.16.7**. `jac start server.jac` → `No module named 'automation_runtime'`.
  - `server.jac:6` imports `automation_runtime`, but only `backend/__pycache__/automation_runtime.cpython-313.pyc` is tracked. The `.py` source (and `notify.py`, which it imports) exists only on branch `origin/anish` (commit `bf46f45c`). Commit `ed769f18` is titled "Merge branch 'anish'" but has **one parent**, and it dropped those two files.
- Pinned `jaclang==0.11.2` + `automation_runtime.py`/`notify.py` restored from `origin/anish`: the server starts, but every endpoint except `api_setup` returns `TypeError: Invalid target object`. The responses are still **HTTP 200** with an `error` field, so the 97 `200`s in the committed `server_stdout.log` prove nothing.
- After also changing `` `root entry `` → `Root entry` in `main.jac` and `root spawn` → `here spawn` (Jac 0.11.2 syntax): all endpoints work. That's the minimal path to a running backend: restore 2 files, apply 2 syntax substitutions, pin the version.

## b. Per-agent behavior (measured against the patched scratch server)

| Agent | Inputs | Logic type | Output "confidence" | Notes |
|---|---|---|---|---|
| HeartbeatMonitor | `sensor.last_ping` | Rule-based threshold (60s/120s) | n/a | **Bug:** "now" is hardcoded `9999999999.0` (`main.jac:71`). Measured: right after `api_setup` it flags **24/24 sensors offline**. A healthy `api_ingest` ping with a real timestamp gets flagged **critical**. Only `reset` (which sets `last_ping=9999999999`) makes sensors look healthy. |
| DeadZoneMapper | sensor status | Rule-based filter | n/a | **Never called** by `run_pipeline`. The UI prints "Mapping dead zone…" on a timer anyway (`App.js:216`). |
| RootCauseAnalyzer | battery, rssi | 3-branch if/else (`battery<20` → BATTERY_DEAD, `rssi<-80` → PHYSICAL_OBSTRUCTION, else HARDWARE_FAULT) | **Hardcoded constants** 0.97 / 0.78 / 0.60, one per branch, not computed | `simulate_dropout` always sets rssi=-95, and no seeded battery is below 55, so **every simulated dropout is diagnosed PHYSICAL_OBSTRUCTION at 0.78** (measured). `router_load` is hardcoded `0`. |
| ReroutingAgent | router children | Rule-based | n/a | **Unreachable.** It only runs for causes `ROUTER_OVERLOAD`/`NETWORK_CONGESTION`, which the analyzer never emits. Measured: 0 reroutes. When it does run, it "reroutes" to the router the sensor is already on. |
| DispatchAgent | diagnosis dict | String template | n/a | `order_sent` is always `False`. `notify.py` (anish branch) sends to Slack/SMTP only if env vars are set; none are by default. UI still says "Work order dispatched to maintenance team ✓". |
| automation_runtime (`estimated_savings_usd`) | counts | Hardcoded: +$2,100 per work order **created**, +$5,200 per reroute | — | **Fabricated metric.** Measured: running the pipeline twice on the same single fault → 2 duplicate work orders and $4,200 "savings". |
| Frontend `apiPost` | API JSON | — | falls back to `0.78` if missing (`App.js:225`) | Reads top-level `reports`, but Jac 0.11.2 nests it under `data.reports`. Even with that fixed, `reports[0]` of `api_run_pipeline` is DispatchAgent's nested report, not the pipeline result (measured report order: `[work_order, pipeline results, endpoint summary]`). So `result.diagnoses` is undefined and the UI takes the `else` branch: **"SEN-042 rerouted. Self-heal SUCCESS ✓"**, while the backend actually issued a work order. *Inferred from code + measured response shape; not observed in a browser.* |
| Frontend "demo mode" | none | **Scripted timeline** (`App.js:258-269`) | literal "78%" | Runs whenever the backend is unreachable, which is always on a clean clone. It shows a reroute via RTR-003 and RSSI neighbors that the backend can't produce. It's labeled only by a small "demo" badge. |

Nothing in the repo calls an LLM. `.env.example` asks for an `OPENAI_API_KEY`, but no code reads it. Calling the agents "AI" or "autonomous" is inaccurate: they are rule-based walkers.

## c. Repo health

- **Tracked files: 37,726**, of which **37,643 are `frontend/node_modules`**. 83 non-vendored files.
- Committed artifacts: `server_stdout.log` (644 KB), `server_stderr.log`, `git_branches.txt`, `git_current_branch.txt`, `git_status.txt` (UTF-16), root `package-lock.json` (empty, named "SentinelMesh"), `.jac/data/anchor_store.db`, `backend/__pycache__/*.pyc`, `.vscode/settings.json`, and two copies of the built frontend (`frontend/build/`, `backend/assets/static/`, 31 files).
- Dead or scaffold code: `backend/mock_data.jac` (README calls it "legacy", nothing imports it), `backend/jactastic/`, `frontend/jactastic/`, `frontend/jactastic1/` (empty `jac create` scaffolds), `backend/examples/walker_example.jac`, `backend/test_syntax.jac` (uses removed `import:py` syntax), `backend/sentinelmesh_ui.jac` (stub walkers that only echo input; old "SentinelMesh" name), `main.jac: debug_root`, and edge types `MeshLink`/`SignalPath`/`ZoneLink`/`RouterLink` (declared but never used).
- Merge-conflict markers: **none found** (`grep -E '^(<<<<<<<|=======|>>>>>>>)( |$)'`, excluding node_modules).
- README vs. tree: `src/autonode.jsx` doesn't exist (the app is `frontend/src/App.js`); there's no root `package.json`; it says React 18 but `package.json` has React 19.2; it says "5-agent pipeline" but 3 agents run; it says "Jac 0.11.2" but the install gives 0.9.0.
- Tests: the one test (`frontend/src/App.test.js`) is the CRA boilerplate "renders learn react link". **1/1 fails.** No backend tests.
- License: **none.** Adding one needs all three contributors' agreement, so I'm flagging it, not adding it.
- GitHub repo description, topics, and homepage: **all empty**.
- Open PRs (both by `buffbiryani`, both `mergeable: false` / dirty):
  - **#1 "Autonode1"** (`autonode1`→`main`, 2026-02-27): renames to "aiutonode", removes node_modules from git, "fixed various backend bugs". 6 files, +37,660/−4,736,334 (the deletions are node_modules).
  - **#2 "Anish"** (`anish`→`main`, 2026-02-28, "last merges"): 14 files, +37,675/−4,736,906. This is where `automation_runtime.py`/`notify.py` live; `main` took a partial copy in `ed769f18`.
  - Left open and untouched, as instructed.

## d. Authorship

See [AUTHORSHIP.md](AUTHORSHIP.md).

## e. Problem framing

**Problem:** In warehouses running battery-powered wireless sensors (cold-chain temperature, gas, vibration), a sensor that silently stops reporting creates a blind spot. Nobody notices until something goes wrong, for example a spoiled cold-storage lot. Even once someone notices, a technician has to work out *why* (dead battery? RF obstruction? overloaded gateway? broken hardware?) before deciding whether a site visit ("truck roll") is needed. The workflow is slow, manual, and sends people out for faults that a remote fix could resolve.

**What this code can honestly be:** a rule-based triage pipeline that (1) detects missed heartbeats, (2) assigns a probable cause from telemetry, (3) separates remotely fixable faults (reroute) from ones that need a site visit, and (4) writes a structured work order. All on **simulated** data, with no field deployment.

**Measurable success metrics the code can produce (on simulated, labeled faults):**

1. **Detection:** % of injected dropouts flagged, plus **false alarms** on healthy sensors (baseline: 24/24 false alarms right after setup).
2. **Diagnosis agreement:** % of injected faults where the predicted cause matches the injected (simulator-labeled) cause. *Caveat: the same team wrote the simulator and the rules, so this measures consistency, not real-world accuracy.*
3. **Triage routing:** % of faults auto-resolved vs. escalated to a work order, compared with what each fault type should get; also the **duplicate work-order rate**.
4. **Time-to-diagnose:** end-to-end latency from dropout to work order or reroute (p50/p95 over runs). Also **setup:** commands and success from a clean clone (baseline: 10 commands, fails at step 6).

## f. Ranked fix list

| # | Issue | Why a reviewer cares | Effort | Expected measurable result |
|---|---|---|---|---|
| 1 | Restore `automation_runtime.py`/`notify.py` from `anish` (credited), apply Jac 0.11.2 syntax fixes, pin `jaclang==0.11.2` | Nothing runs today | 15m | Clean-clone backend: fails → starts; endpoints OK 1/12 → 12/12 |
| 2 | Untrack node_modules, logs, git_*.txt, db, pyc, duplicate build; fix .gitignore | First impression; clone time and size | 10m | Tracked files 37,726 → <100 |
| 3 | Honest labeling: remove `estimated_savings_usd`; relabel confidence as fixed per-rule values (not computed); remove the fake "dispatched ✓" and DeadZoneMapper log lines; remove the scripted demo or label it "SCRIPTED – not live"; README says "rule-based" and "simulated" | Honesty is the top criterion | 30m | 0 fabricated outputs in API/UI |
| 4 | Clock bug: use `time.time()` in HeartbeatMonitor/reset | Detector is wrong on real pings | 10m | False alarms after setup 24 → 0; healthy ingest flagged → not flagged |
| 5 | Frontend response parsing (`data.reports`, pick the pipeline report) | UI reports self-heal success when a work order was issued | 15m | UI shows the actual diagnosis and work order |
| 6 | Labeled fault injection (`failure_mode`: battery / obstruction / hardware / router_overload); analyzer uses router load so the reroute path is reachable | Without it, diagnosis can't be evaluated and self-heal never happens | 25m | Diagnosis agreement and routing metrics become measurable |
| 7 | Dedup work orders for sensors that already have an open one | Duplicate truck rolls are exactly the cost being targeted | 15m | Duplicate WOs on re-run: 1 → 0 |
| 8 | One-command setup `run.ps1`/`run.sh` (venv, pinned deps, backend + frontend) | Reliability, reviewer can try it | 20m | 10 commands/2 terminals → 1 command |
| 9 | Eval harness `eval/run_eval.py`: 24 sensors × fault modes × 3 repeats + multi-sensor dropouts → `eval/results.md` | Evidence for every claim | 40m | Metrics 1–4 above |
| 10 | Replace the boilerplate test with a working smoke test | Green CI signal | 10m | Tests 0/1 → N/N |
| 11 | README rewrite (problem, mermaid, quickstart, API, results, limitations, credits) | Clear framing | 30m | — |
| — | Wire DeadZoneMapper into the pipeline, or label it unused | Accuracy of agent claims | 10m | 3 → 4 agents actually run (or the README says 4) |
| — | LICENSE | Needs all 3 authors' consent | — | Flag only |
| — | Optional LLM diagnosis path | No credentials provided | — | **Skip** unless an API key is given |

**Selected for the ~3h timebox:** 1–9 plus 11 (≈3h40m estimated, so #10 and DeadZoneMapper wiring go only if time allows).
PR split: PR1 = #1, #2, #3 · PR2 = #8 · PR3 = #6 + #9 (baseline numbers on un-fixed logic) · PR4 = #4, #5, #7 (before/after from the harness) · PR5 = #11.

## Blocker

**`gh` is not installed** on this machine (`gh: command not found`; not on PATH or in the winget links). Step 2 needs `gh pr create` / merge. Stopped here as instructed.
