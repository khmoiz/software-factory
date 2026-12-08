#!/bin/bash
# Audit: is real local data already on GitHub? Tracked files at origin/main, plus all issue/PR bodies and comments.
# Usage: audit_private.sh [repo ...]   (default: loopview monk software-factory under ~/Desktop/personal_coding, owner khmoiz)
# Prints kinds and locations only, never values.
G="$(dirname "$0")/private_guard.py"
T=$(mktemp -d "${TMPDIR:-/tmp}/audit.XXXX")
REPOS=("$@"); [ ${#REPOS[@]} -eq 0 ] && REPOS=(loopview monk software-factory)
for r in "${REPOS[@]}"; do
  d=~/Desktop/personal_coding/$r; git -C "$d" fetch -q origin
  git -C "$d" ls-files -z | while IFS= read -r -d '' f; do
    git -C "$d" show "origin/main:$f" 2>/dev/null | grep -Iq . || continue   # skip binary or missing
    git -C "$d" show "origin/main:$f" > "$T/blob" 2>/dev/null
    out=$(python3 "$G" "$T/blob" 2>/dev/null | grep -v BLOCKED | sort -u | tr '\n' ';')
    [ -n "$out" ] && echo "FILE $r/$f: $out"
  done
  gh api --paginate "repos/khmoiz/$r/issues?state=all&per_page=100" --jq '.[] | "\(.number)\t\(.body // "")" | gsub("\n";" ")' > "$T/issues"
  gh api --paginate "repos/khmoiz/$r/issues/comments?per_page=100" --jq '.[] | "\(.issue_url|split("/")|last) comment \(.id)\t\(.body // "")" | gsub("\n";" ")' > "$T/comments"
  for k in issues comments; do
    python3 "$G" "$T/$k" 2>/dev/null | grep -v BLOCKED | while read -r kind _ n; do echo "GH $r $k: $kind at $(sed -n "${n}p" "$T/$k" | cut -f1)"; done
  done
done | sort | uniq -c | sort -rn
mv "$T" ~/.Trash/ 2>/dev/null || true
