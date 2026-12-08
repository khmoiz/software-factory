#!/usr/bin/env bash
# Post one orchestrator intervention line: intervene.sh <owner/repo> <pr> <kind> <reason>
set -euo pipefail
KINDS="fix override rereview body-edit hand-merge rebase close other"
if [ "$#" -lt 4 ]; then
  echo "usage: intervene.sh <owner/repo> <pr> <kind> <reason>" >&2
  exit 2
fi
repo=$1 pr=$2 kind=$3
shift 3
reason="$*"
case "$reason" in
  *$'\n'*|*$'\r'*) echo "intervene: reason must be one line (no newline or carriage return)" >&2; exit 2 ;;
esac
case " $KINDS " in
  *" $kind "*) ;;
  *) echo "intervene: bad kind '$kind'; valid kinds: $(echo $KINDS | tr ' ' ',')" >&2; exit 2 ;;
esac
[[ "$pr" =~ ^[0-9]+$ ]] || { echo "intervene: pr must be a number" >&2; exit 2; }
gh pr comment "$pr" --repo "$repo" --body "Orchestrator: intervention $kind: $reason"
# The label lets a PR list filter on interventions. Create it only when the first add fails (missing label).
gh pr edit "$pr" --repo "$repo" --add-label intervened 2>/dev/null || {
  gh label create intervened --repo "$repo" --color D93F0B --description "An orchestrator intervention line is on this PR"
  gh pr edit "$pr" --repo "$repo" --add-label intervened
}
