#!/usr/bin/env bash
# Benchmark WattClaw against a real repo. Usage:
#   ./examples/bench_real_repo.sh /path/to/repo "task description"
#
# Produces:
#   <repo>/.wattclaw/index.sqlite
#   prints AI Coding Power Bill comparing baseline vs. WattClaw
#   writes evidence packet to /tmp/<event_id>.html
set -euo pipefail

REPO="${1:?usage: $0 /path/to/repo 'task description'}"
TASK="${2:?usage: $0 /path/to/repo 'task description'}"

WC="${WATTCLAW_BIN:-wattclaw}"

echo "== scan =="
"$WC" scan "$REPO"

echo "== bench =="
"$WC" bench "$TASK" --repo "$REPO"

echo "== program report =="
"$WC" report --repo "$REPO"

# Grab the last wattclaw event for the evidence packet.
EID="$(sqlite3 "$REPO/.wattclaw/index.sqlite" \
       "SELECT event_id FROM events WHERE arm='wattclaw' ORDER BY started_at DESC LIMIT 1")"

OUT="/tmp/wattclaw-evidence-$EID.html"
"$WC" evidence "$EID" --repo "$REPO" --format html --out "$OUT" >/dev/null
echo "Evidence packet: $OUT"
