#!/usr/bin/env bash
# One-command dev launcher for the WattClaw Next.js GUI.
#
#   ./scripts/dev_web.sh [/path/to/repo]
#
# Spawns:
#   - wattclaw web-api on :8090 (FastAPI backend)
#   - npm run dev on :3000 (Next.js frontend)
# Tears both down on Ctrl-C.
set -euo pipefail

REPO="${1:-$(pwd)}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WEB="$ROOT/web"
WC="$ROOT/.venv/bin/wattclaw"
[ -x "$WC" ] || WC="wattclaw"

if [ ! -d "$WEB/node_modules" ]; then
  echo "── installing npm deps (one-time) ──"
  (cd "$WEB" && npm install)
fi

echo "── starting wattclaw web-api on :8090 (repo: $REPO) ──"
"$WC" web-api --repo "$REPO" --port 8090 &
API_PID=$!
trap 'kill $API_PID 2>/dev/null || true; pkill -f "next dev" 2>/dev/null || true' EXIT INT TERM

echo "── starting Next.js on :3000 ──"
echo "    → open http://localhost:3000"
(cd "$WEB" && npm run dev)
