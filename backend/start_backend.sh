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
#   BACKEND_HOST / BACKEND_PORT  bind address / port  (default: 127.0.0.1 / 8001)
#   BHASHINI_FRONTEND_DIST     built UI to serve     (default: <repo>/frontend/dist)
#   BHASHINI_COOKIE_SECURE=1   set when the site is served over HTTPS
#   BHASHINI_ALLOW_REGISTRATION=0  close public sign-up
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

export PYTHONPATH="$ROOT:$ROOT/backend"
export BHASHINI_STORAGE_ROOT="${BHASHINI_STORAGE_ROOT:-$ROOT/db/storage}"
MFT_HOME="${MFT_HOME:-/home/virtal_envs/multi-file-format-translator}"
[ -f "$MFT_HOME/activate.sh" ] && source "$MFT_HOME/activate.sh"
export BHASHINI_IIITH_ONEMT_DIR="${BHASHINI_IIITH_ONEMT_DIR:-$MFT_HOME/model/onemtbig/models/model_onemtbig/1}"

if [[ -z "${DATABASE_URL:-}" ]]; then
  python "$ROOT/db/local_postgres.py" start >/dev/null
  DATABASE_URL="$(python "$ROOT/db/local_postgres.py" url | tail -1)"
  export DATABASE_URL
fi

echo "model:    $BHASHINI_IIITH_ONEMT_DIR"
echo "storage:  $BHASHINI_STORAGE_ROOT"
echo "database: ${DATABASE_URL%%\?*}"
cd "$ROOT/backend"
# One worker on purpose: the job queue and the loaded model live in this process.
# --proxy-headers lets login throttling and audit logs see the real client IP behind nginx.
exec uvicorn app:app --host "${BACKEND_HOST:-127.0.0.1}" --port "${BACKEND_PORT:-8001}" \
  --workers 1 --proxy-headers --forwarded-allow-ips "${FORWARDED_ALLOW_IPS:-127.0.0.1}"
