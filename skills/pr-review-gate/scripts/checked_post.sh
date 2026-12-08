#!/usr/bin/env bash
# Post to GitHub only when the body passes ste-lint (0 hard) and holds no local path.
#   checked_post.sh <body-file> gh issue comment 12 -R owner/repo --body-file <body-file>
# The gh command follows the body file. Exit 1 and post nothing when the check fails.
# shortcut: a manual wrapper until the owner wires gh_body_lint.py (software-factory #58) as a pre_tool_call hook.
set -euo pipefail
f="$1"; shift
[ -f "$f" ] || { echo "no body file: $f"; exit 1; }
out=$(python3 ~/.hermes/skills/creative/asd-ste100/scripts/ste-lint.py "$f" || true)
if ! grep -q "(0 hard" <<<"$out"; then echo "$out" | grep -v "^$" | head -10; echo "NOT POSTED: fix the hard findings"; exit 1; fi
if grep -nE '/(Users|home)/[^/[:space:]]+/' "$f"; then echo "NOT POSTED: local path"; exit 1; fi
python3 "$(dirname "$0")/private_guard.py" "$f" || { echo "NOT POSTED: real local data"; exit 1; }
"$@"
