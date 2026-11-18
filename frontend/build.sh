#!/usr/bin/env bash
# Build the production UI into frontend/dist (static files).
#
#   bash frontend/build.sh
#
# Needs Node.js 20+. The build is same-origin: the backend (backend/start_backend.sh)
# serves frontend/dist and /api on one port, so nothing else has to be configured.
# Only set VITE_API_BASE_URL (e.g. https://api.example.org) if the API runs elsewhere.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

if [ -f package-lock.json ]; then npm ci --no-audit --no-fund; else npm install --no-audit --no-fund; fi
npm run build

echo
echo "Built: $(pwd)/dist  ($(du -sh dist | cut -f1))"
echo "Start the app with: bash ../backend/start_backend.sh"
