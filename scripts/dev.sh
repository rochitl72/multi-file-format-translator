#!/usr/bin/env bash
# Start FastAPI (8001) + Vite (5173) from the repository root.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

BACKEND_PORT="${BACKEND_PORT:-8001}"
FRONTEND_HOST="${FRONTEND_HOST:-127.0.0.1}"

if [[ ! -d .venv ]]; then
  echo "No .venv found. Create it and install deps:"
  echo "  python3 -m venv .venv && .venv/bin/pip install -r requirements.txt"
  exit 1
fi

if [[ ! -d frontend/node_modules ]]; then
  echo "Installing frontend dependencies..."
  (cd frontend && npm install)
fi

cleanup() {
  local p
  for p in $(jobs -p 2>/dev/null); do
    kill "$p" 2>/dev/null || true
  done
}
trap cleanup EXIT INT TERM

echo "Backend: http://127.0.0.1:${BACKEND_PORT}  (API + job downloads)"
echo "Frontend: http://${FRONTEND_HOST}:5173  (Vite proxies /api → backend)"
echo ""

export PYTHONPATH="${ROOT}:${ROOT}/backend"
.venv/bin/uvicorn backend.app:app --host 127.0.0.1 --port "${BACKEND_PORT}" --reload &
(cd frontend && npm run dev -- --host "${FRONTEND_HOST}") &

wait
