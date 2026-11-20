#!/usr/bin/env bash
# Start the API on 127.0.0.1:8001 with PostgreSQL, per-user storage and the
# model taken from their standard places. Safe to run repeatedly.
#
#   bash backend/start_backend.sh
#
# Settings come from db/dbconfig.env (copy db/dbconfig.example.env): database,
# STORAGE_ROOT / INPUT_ROOT / OUTPUT_ROOT / LOG_ROOT, model folder, port, ...
# Variables already exported in the environment override the file.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PYTHONPATH="$ROOT:$ROOT/backend"

# Remember what was set from outside so the file never overrides it.
CFG="${BHASHINI_DBCONFIG:-$ROOT/db/dbconfig.env}"
if [ -f "$CFG" ]; then
  while IFS= read -r line; do
    case "$line" in ''|'#'*) continue ;; esac
    key="${line%%=*}"; key="${key#export }"; key="${key// /}"
    [[ "$key" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || continue
    [ -n "${!key:-}" ] && continue
    val="${line#*=}"; val="${val#"${val%%[![:space:]]*}"}"; val="${val%"${val##*[![:space:]]}"}"
    if [[ "$val" == \"*\" || "$val" == \'*\' ]]; then val="${val:1:${#val}-2}"; fi
    [ -n "$val" ] && export "$key=$val"
  done < "$CFG"
fi

export BHASHINI_STORAGE_ROOT="${STORAGE_ROOT:-${BHASHINI_STORAGE_ROOT:-$ROOT/db/storage}}"
MFT_HOME="${MFT_HOME:-/home/virtal_envs/multi-file-format-translator}"
[ -f "$MFT_HOME/activate.sh" ] && source "$MFT_HOME/activate.sh"
export BHASHINI_IIITH_ONEMT_DIR="${BHASHINI_IIITH_ONEMT_DIR:-$MFT_HOME/model/onemtbig/models/model_onemtbig/1}"

# External PostgreSQL (DATABASE_URL or DB_HOST) -> use it. Otherwise start the bundled private one.
if [[ -z "${DATABASE_URL:-}" && -z "${DB_HOST:-}" ]]; then
  python "$ROOT/db/local_postgres.py" start >/dev/null
  DATABASE_URL="$(python "$ROOT/db/local_postgres.py" url | tail -1)"
  export DATABASE_URL
fi

echo "model:    $BHASHINI_IIITH_ONEMT_DIR"
echo "config:   $([ -f "$CFG" ] && echo "$CFG" || echo "(none; defaults)")"
echo "inputs:   ${INPUT_ROOT:-$BHASHINI_STORAGE_ROOT}"
echo "outputs:  ${OUTPUT_ROOT:-$BHASHINI_STORAGE_ROOT}"
echo "logs:     ${LOG_ROOT:-$BHASHINI_STORAGE_ROOT}"
if [[ -n "${DATABASE_URL:-}" ]]; then echo "database: ${DATABASE_URL%%\?*}"; else echo "database: ${DB_USER:-postgres}@${DB_HOST}:${DB_PORT:-5432}/${DB_NAME:-translator}"; fi
cd "$ROOT/backend"
# One worker on purpose: the job queue and the loaded model live in this process.
# --proxy-headers lets login throttling and audit logs see the real client IP behind nginx.
exec uvicorn app:app --host "${BACKEND_HOST:-127.0.0.1}" --port "${BACKEND_PORT:-8001}" \
  --workers 1 --proxy-headers --forwarded-allow-ips "${FORWARDED_ALLOW_IPS:-127.0.0.1}"
