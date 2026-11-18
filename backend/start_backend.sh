#!/usr/bin/env bash
# Start the API on 127.0.0.1:8001 with PostgreSQL, per-user storage and the
# model taken from their standard places. Safe to run repeatedly.
#
#   bash backend/start_backend.sh
#
# Override any of these in the environment:
#   BHASHINI_IIITH_ONEMT_DIR   model "…/model_onemtbig/1" folder
#   BHASHINI_STORAGE_ROOT      per-user files        (default: <repo>/db/storage)
#   DATABASE_URL               database              (default: local Postgres in db/postgres)
#   BACKEND_PORT               port                  (default: 8001)
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

export PYTHONPATH="$ROOT:$ROOT/backend"
export BHASHINI_STORAGE_ROOT="${BHASHINI_STORAGE_ROOT:-$ROOT/db/storage}"
export BHASHINI_IIITH_ONEMT_DIR="${BHASHINI_IIITH_ONEMT_DIR:-/home/virtal_envs/bhashini_iiith-2/onemtbig/models/model_onemtbig/1}"

if [[ -z "${DATABASE_URL:-}" ]]; then
  python "$ROOT/db/local_postgres.py" start >/dev/null
  DATABASE_URL="$(python "$ROOT/db/local_postgres.py" url | tail -1)"
  export DATABASE_URL
fi

echo "model:    $BHASHINI_IIITH_ONEMT_DIR"
echo "storage:  $BHASHINI_STORAGE_ROOT"
echo "database: ${DATABASE_URL%%\?*}"
cd "$ROOT/backend"
exec uvicorn app:app --host 127.0.0.1 --port "${BACKEND_PORT:-8001}"
