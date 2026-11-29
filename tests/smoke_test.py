"""Smoke test: start the Jac backend and call every public API walker once.

Usage:
    python tests/smoke_test.py                 # starts backend/server.jac itself
    python tests/smoke_test.py --url URL       # test an already-running server
    JAC_BIN=/path/to/jac python tests/smoke_test.py   # use a specific jac binary

Note: `jac start` returns HTTP 200 even when a walker raises, so this checks
the `data.error` field of every response, not just the status code.
Exit code 0 only if every endpoint succeeds.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import shutil
import subprocess
import sys
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"

# Every `walker:pub api_*` in backend/server.jac, in a sensible call order.
ENDPOINTS = [
    ("api_setup", {}),
    ("api_reset", {"reset_metrics": True}),
    ("api_state", {}),
    ("api_heartbeat", {}),
    ("api_ingest", {"sensor_id": "SEN-001", "battery": 90, "rssi": -50, "auto_run": False}),
    ("api_simulate_dropout", {"sensor_id": "SEN-042", "auto_run": False}),
    ("api_diagnose", {"sensor_id": "SEN-042"}),
    ("api_run_pipeline", {}),
    ("api_dispatch", {"sensor_id": "SEN-042"}),
    ("api_business_metrics", {}),
    ("api_notification_health", {}),
    ("api_reset", {"reset_metrics": True}),
]


def find_jac() -> str:
    if os.environ.get("JAC_BIN"):
        return os.environ["JAC_BIN"]
    for cand in (BACKEND / ".venv" / "Scripts" / "jac.exe", BACKEND / ".venv" / "bin" / "jac"):
        if cand.exists():
            return str(cand)
    found = shutil.which("jac")
    if not found:
        sys.exit("jac not found: run ./run.ps1 or ./run.sh --setup-only first")
    return found


def start_server(port: int, log_path: pathlib.Path, fresh: bool = False) -> subprocess.Popen:
    """Start `jac start server.jac`. fresh=True deletes the persisted graph
    (backend/.jac/data) first, so api_setup builds a brand-new warehouse."""
    if fresh:
        shutil.rmtree(BACKEND / ".jac" / "data", ignore_errors=True)
    log = open(log_path, "w", encoding="utf-8", errors="replace")
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    proc = subprocess.Popen([find_jac(), "start", "server.jac", "-p", str(port)],
                            cwd=BACKEND, stdout=log, stderr=subprocess.STDOUT, env=env)
    deadline = time.time() + 90
    while time.time() < deadline:
        if proc.poll() is not None:
            sys.exit(f"server exited early (code {proc.returncode}); see {log_path}")
        if "Server ready" in log_path.read_text(encoding="utf-8", errors="replace"):
            return proc
        time.sleep(0.5)
    proc.kill()
    sys.exit(f"server did not become ready in 90s; see {log_path}")


def call(base: str, ep: str, body: dict) -> dict:
    req = urllib.request.Request(f"{base}/walker/{ep}", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def stop(proc: subprocess.Popen) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
    else:
        proc.terminate()
    proc.wait(timeout=15)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url")
    ap.add_argument("--port", type=int, default=8077)
    args = ap.parse_args()

    proc = None
    base = args.url
    if not base:
        proc = start_server(args.port, ROOT / "tests" / "smoke_server.log", fresh=True)
        base = f"http://localhost:{args.port}"
    ok = 0
    try:
        for ep, body in ENDPOINTS:
            try:
                data = call(base, ep, body).get("data", {})
                err = data.get("error")
            except Exception as exc:  # network / JSON failure
                err = repr(exc)
            status = "OK  " if not err else "FAIL"
            ok += not err
            print(f"{status} {ep:26s} {'' if not err else str(err)[:90]}")
    finally:
        if proc:
            stop(proc)
    print(f"\nSMOKE: {ok}/{len(ENDPOINTS)} endpoint calls succeeded "
          f"({len({e for e, _ in ENDPOINTS})} distinct endpoints)")
    return 0 if ok == len(ENDPOINTS) else 1


if __name__ == "__main__":
    sys.exit(main())
