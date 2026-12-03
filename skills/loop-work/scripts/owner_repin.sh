#!/bin/bash
# Owner-only guard re-pin (G17 refuses agents). Run in the owner's own Terminal:
#   bash ~/.hermes/skills/software-development/loop-work/scripts/owner_repin.sh
# Archives HEAD's loop/, smokes it, moves the old pin aside (no deletes), swaps the new one in.
set -euo pipefail
REPO=${REPO:-~/Desktop/personal_coding/linkedin-scraper-to-listing}
H=~/.hermes/agent-hooks
SKILL=$(cd "$(dirname "$0")" && pwd)
cd "$REPO"
SHA=$(git rev-parse --short HEAD)
NEW=$H/loop-guard-pinned.new-$(date +%s)
mkdir -p "$NEW"
git archive HEAD loop | tar -x -C "$NEW"
echo "$SHA" > "$NEW/PINNED_COMMIT"
env -u PYTHONPATH .venv-career/bin/python "$SKILL/guard_repin_smoke.py" "$NEW"
OLD=$(cat "$H/loop-guard-pinned/PINNED_COMMIT" 2>/dev/null || echo unknown)
mv "$H/loop-guard-pinned" "$H/loop-guard-pinned.old-$OLD-$(date +%s)"
mv "$NEW" "$H/loop-guard-pinned"
echo "guard re-pinned: $OLD -> $SHA"
