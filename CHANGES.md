# Baseline vs. changes

"Before" = hackathon `main` at `ed769f18` (audited in [AUDIT.md](AUDIT.md)). "After" = `main` after PRs #3–#8.
All runs: Windows 11, Python 3.13.1, Node 24.13.1, 2026-11-29. Every number comes from the command shown next to it.

| # | Metric | Before | After | Command |
|---|---|---|---|---|
| 1 | Setup from a clean clone | 10 commands, 2 terminals; **fails at step 6** (`jac create .` → `ModuleNotFoundError: sniffio`) | **1 command**; fresh clone setup in 69 s, exit 0 | before: README steps verbatim (AUDIT.md §a); after: `.\run.ps1 -SetupOnly` timed with `Measure-Command` in a fresh clone |
| 2 | jaclang version installed | 0.9.0 (README) / 0.16.7 (requirements.txt), unpinned | 0.11.2, pinned | `pip list` after each install path |
| 3 | API endpoints working | **0/11**: server won't start (`No module named 'automation_runtime'`). 4/11 with the missing modules restored but no syntax fix | **11/11** (12/12 calls) | `python tests/smoke_test.py` |
| 4 | Tracked files | 37,726 (37,643 in `frontend/node_modules`) | 36 after cleanup (#3); 40 now, incl. new tests, eval and docs | `git ls-files \| wc -l` |
| 5 | Frontend compiles | no: eslint `rules-of-hooks` error (component named `autonode`) | `Compiled successfully.` | `npx react-scripts build` |
| 6 | Frontend tests | 0/1 (CRA boilerplate "learn react") | 3/3 | `npx react-scripts test --watchAll=false` |
| 7 | Regression checks (below) | **0/7** | **7/7** | `python tests/regression_test.py` |
| 8 | Sensors flagged offline right after setup | **24/24** | 0/24 | regression R1 |
| 9 | Healthy real-time ping flagged | yes (`SEN-001` critical) | no | regression R2 |
| 10 | Work orders for 1 fault over 2 pipeline runs | **2** | 1 (duplicates 1 → 0) | regression R3 |
| 11 | `estimated_savings_usd` after those 2 runs | **$4,200** (hardcoded $2,100 per work order *created*) | removed | regression R4 |
| 12 | Diagnosis "confidence" | hardcoded per rule (0.97 / 0.78 / 0.60) | removed; diagnosis names the rule that fired | regression R5 |
| 13 | Self-heal (reroute) reachable | no: 0 reroutes, the branch could never run | yes: 72/72 router-overload trials rerouted | regression R6; `python eval/run_eval.py` |
| 14 | Diagnosis follows telemetry | every simulated dropout → `PHYSICAL_OBSTRUCTION` (only one fault type existed) | 4 labeled fault types; 288/288 single-fault agreement (by construction, see README) | regression R7; `python eval/run_eval.py` |
| 15 | Agents that run in the pipeline | 3 of the 5 claimed (DeadZoneMapper never called, ReroutingAgent unreachable) | 5 of 5 | code reading (AUDIT.md §b); eval output contains `dead_zone` and `reroutes` |
| 16 | UI after a work order is issued | printed "Self-heal SUCCESS" (read the wrong response field) | shows the actual diagnosis, rule, and work order | code + measured response shape (AUDIT.md §b); `App.test.js` envelope test. **Not yet click-tested in a browser** |
| 17 | UI when backend is down | scripted timeline showing a reroute that couldn't happen | "BACKEND OFFLINE"; actions disabled | `App.test.js` offline test |
| 18 | Evaluation evidence | none | 288 single-fault trials + 72 control checks + 18 multi-fault runs | `python eval/run_eval.py --repeats 3` → [eval/results.md](eval/results.md) |
| 19 | False alarms, healthy controls | not measurable (24/24 after setup, row 8) | 0/72 sensor-checks; 0/6,624 during fault trials | `python eval/run_eval.py` |
| 20 | Latency, inject + full pipeline | not measured | p50 56 ms, p95 100 ms (p50 ranged 22–56 ms over 5 runs) | `python eval/run_eval.py` |

## Bugs fixed

| Symptom | Cause | Fix | PR |
|---|---|---|---|
| Backend won't start | `ed769f18` ("merge", one parent) dropped `automation_runtime.py` / `notify.py` | restored from `anish` branch (author: Anish Nandamuri) | #3 |
| All endpoints but setup return `Invalid target object` (HTTP 200) | pre-0.11 Jac syntax (`` `root entry``, `root spawn`) | `Root entry`, `here spawn`; pin jaclang 0.11.2 | #3 |
| `api_dispatch` crashes | `DispatchAgent.work_order_data` never defined on `main` | ported from `anish` branch | #3 |
| Frontend shows compile error | component named lowercase `autonode` | `Autonode` | #4 |
| 24/24 false offline; healthy pings flagged | "now" hardcoded to `9999999999` | `time.time()` plus a labeled healthy-ping simulator | #5 |
| Duplicate work orders | no open-work-order state | `Sensor.open_work_order`; repeats → `suppressed_duplicates` | #5 |
| Self-heal never happens | reroute only for causes never emitted; router load hardcoded 0 | real router load, `ROUTER_OVERLOAD` rule, reroute to least-loaded other router | #5 |
| UI reports success on a work order | read top-level `reports[0]`; Jac nests it under `data.reports`, and the endpoint's report is last | unwrap envelope, take last report, surface `data.error` | #5 |
| Reroute "cured" an obstructed sensor (found by the eval, scenario M1) | `ReroutingAgent` cleared any injected fault | only router congestion is cured; other faults escalate next run (M1 2nd-run work orders 0 → 3) | #6 |
| Eval/latency inflated ~2 s per call | Python `urllib` tries IPv6 for `localhost` on Windows | clients use `127.0.0.1` | #6 |
| `run.ps1` started the app but `'react-scripts' is not recognized` (existing checkouts) | setup checked only that `node_modules/.bin` existed; #3 left empty folders behind | check for the `react-scripts` binary | #8 |
| Demo opened with 7 sensors already down after running the eval | tests/eval share `backend/.jac/data` and ended with faults injected | reset the graph before exiting | #8 |

## Not done / flagged

- **LICENSE:** not added. It needs agreement from all three contributors.
- **Open PRs #1 and #2:** not touched. #3 supersedes the node_modules removal in #1 and the restored modules in #2.
- **History still contains `node_modules`:** clone size is unchanged (57 MB `.git`). Shrinking it needs a history rewrite and force-push, which I didn't do.
- **Optional LLM diagnosis path:** skipped. No credentials, and no real labeled data to evaluate it against.
- `run.sh` is untested on macOS/Linux, and the UI hasn't been click-tested by a human.
