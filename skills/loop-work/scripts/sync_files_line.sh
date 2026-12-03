#!/usr/bin/env bash
# Make a card body's "Your files only:" line match the newest packet's files list (the file guard reads the body).
# Usage: bash sync_files_line.sh <card>
set -eu
cd "$HOME/Desktop/personal_coding/linkedin-scraper-to-listing"
C=$1
hermes kanban --board jobhunter show "$C" --json > "$TMPDIR/card.json"
jq -r '[.comments[].body | select(test("\"kind\": *\"packet\""))] | last' "$TMPDIR/card.json" | sed 's/^LOOP //' > "$TMPDIR/pkt.json"
echo "packet rev $(jq -r .revision "$TMPDIR/pkt.json"), $(jq '.files|length' "$TMPDIR/pkt.json") files"
LINE="Your files only: $(jq -r '[.files[] | "`" + . + "`"] | join(", ")' "$TMPDIR/pkt.json"), \`runs/loop/$C/\`"
jq -r .task.body "$TMPDIR/card.json" > "$TMPDIR/body.md"
awk -v line="$LINE" 'BEGIN{d=0} /^Your files only:/ && !d {print line; d=1; next} {print}' "$TMPDIR/body.md" > "$TMPDIR/body2.md"
grep -m1 "^Your files only:" "$TMPDIR/body2.md" | cut -c1-400
hermes kanban --board jobhunter edit "$C" --body "$(cat "$TMPDIR/body2.md")" | tail -1
