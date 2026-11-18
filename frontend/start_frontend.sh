#!/usr/bin/env bash
# Start the web UI (Vite) on 127.0.0.1:5173; it proxies /api to the backend.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
[[ -d node_modules ]] || npm install
exec npm run dev -- --host "${FRONTEND_HOST:-127.0.0.1}"
