#!/usr/bin/env bash
# autonode one-command setup + run (macOS / Linux / Git Bash)
#   ./run.sh                set up (first run only) and start backend :8000 + frontend :3000
#   ./run.sh --setup-only   install dependencies, then exit
#   ./run.sh --smoke        install dependencies, run tests/smoke_test.py, then exit
#   ./run.sh --backend-only start only the Jac API on :8000
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
BACKEND="$ROOT/backend"; FRONTEND="$ROOT/frontend"; VENV="$BACKEND/.venv"
MODE="${1:-run}"

PY_SYS="$(command -v python3 || command -v python || true)"
[ -n "$PY_SYS" ] || { echo "Missing python (3.11+ required)"; exit 1; }
"$PY_SYS" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' \
  || { echo "Python 3.11+ required"; exit 1; }

if [ -x "$VENV/bin/jac" ]; then BIN="$VENV/bin"; elif [ -x "$VENV/Scripts/jac.exe" ]; then BIN="$VENV/Scripts"; else
  echo "[setup] creating backend/.venv and installing backend/requirements.txt"
  "$PY_SYS" -m venv "$VENV"
  if [ -d "$VENV/bin" ]; then BIN="$VENV/bin"; else BIN="$VENV/Scripts"; fi
  "$BIN/python" -m pip install --disable-pip-version-check -q -r "$BACKEND/requirements.txt"
fi

if [ "$MODE" = "--smoke" ]; then exec "$BIN/python" "$ROOT/tests/smoke_test.py"; fi

if [ "$MODE" != "--backend-only" ]; then
  command -v npm >/dev/null || { echo "Missing npm (Node.js 18+ required)"; exit 1; }
  if [ ! -d "$FRONTEND/node_modules/.bin" ]; then
    echo "[setup] npm ci (frontend, from package-lock.json)"
    (cd "$FRONTEND" && npm ci --no-audit --no-fund --loglevel=error)
  fi
fi
if [ "$MODE" = "--setup-only" ]; then echo "[setup] done"; exit 0; fi

echo "[run] backend  -> http://localhost:8000  (jac start server.jac)"
(cd "$BACKEND" && exec "$BIN/jac" start server.jac -p 8000) &
BE_PID=$!
trap 'kill $BE_PID 2>/dev/null || true' EXIT INT TERM
if [ "$MODE" = "--backend-only" ]; then wait $BE_PID; exit; fi
echo "[run] frontend -> http://localhost:3000  (Ctrl+C stops both)"
cd "$FRONTEND" && npm start
