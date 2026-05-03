#!/usr/bin/env bash
# One-click WattClaw demo. Usage:
#   ./scripts/demo.sh /path/to/repo "task description"
#
# Runs scan → bench → impact → evidence end-to-end on the given repo and
# opens the AI Coding Power Bill HTML in the default browser.
#
# Assumes `wattclaw` is on PATH (or VENV/.venv/bin/wattclaw) and the repo is a
# directory you have read access to. Skips noisy data/log dirs by default;
# pass WATTCLAW_IGNORE="venv .next dist" to extend.
set -euo pipefail

REPO="${1:?usage: $0 /path/to/repo 'task description'}"
TASK="${2:?usage: $0 /path/to/repo 'task description'}"

WC="${WATTCLAW_BIN:-wattclaw}"
if ! command -v "$WC" >/dev/null 2>&1 && [ -x "./.venv/bin/wattclaw" ]; then
  WC="./.venv/bin/wattclaw"
fi
if ! command -v "$WC" >/dev/null 2>&1; then
  echo "wattclaw CLI not found. \`pip install -e .\` or set WATTCLAW_BIN=." >&2
  exit 1
fi

EXTRA_IGNORES=""
for d in data logs models venv node_modules dist build .next ${WATTCLAW_IGNORE:-}; do
  EXTRA_IGNORES="$EXTRA_IGNORES --ignore $d"
done

echo "── 1. scan ──────────────────────────────────────────"
"$WC" scan "$REPO" $EXTRA_IGNORES

echo
echo "── 2. bench (baseline vs wattclaw, no API keys needed) ──"
"$WC" bench "$TASK" --repo "$REPO"

echo
echo "── 3. impact (executive one-screen summary) ─────────"
"$WC" impact --repo "$REPO"

echo
echo "── 4. evidence packet (SHA-256-hashed, HTML) ────────"
EID="$(sqlite3 "$REPO/.wattclaw/index.sqlite" \
       "SELECT event_id FROM events WHERE arm='wattclaw' ORDER BY started_at DESC LIMIT 1")"
OUT="/tmp/wattclaw-demo-$EID.html"
"$WC" evidence "$EID" --repo "$REPO" --format html --out "$OUT" >/dev/null
echo "Wrote $OUT"

case "$(uname)" in
  Darwin) open "$OUT" ;;
  Linux)  xdg-open "$OUT" >/dev/null 2>&1 || true ;;
esac

echo
echo "Done. Run \`$WC proof-pack --repo $REPO --out ./customer-proof-pack\`"
echo "to assemble the full /customer-proof-pack/ folder."
