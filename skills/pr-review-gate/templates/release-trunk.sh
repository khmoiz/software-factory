#!/usr/bin/env bash
# Trunk release after the release PR passes review. Copy, set the four values, run in the background with notify.
# Every step stops the script on failure; nothing is tagged unless main CI is green.
set -euo pipefail
R=owner/repo; V=vX.Y.Z; PR=NNN; NOTES=~/.hermes/cache/scratch/<repo>-$V-notes.md
S=~/.hermes/cache/scratch; K=~/.hermes/skills/software-development/pr-review-gate/scripts
MINOR=${V%.*}   # vX.Y
cd $S && python3 -u merge_pr.py $R $PR "chore(release): $V (#$PR)"   # or $K/merge_when_green.py
[ "$(gh pr view $PR -R $R --json state --jq .state)" = MERGED ] || { echo "not merged"; exit 1; }
SHA=$(gh pr view $PR -R $R --json mergeCommit --jq .mergeCommit.oid); echo "merge $SHA"
cd ~/Desktop/personal_coding/${R#*/} && git pull -q
gh workflow run ci -R $R --ref main; sleep 20
RUN=$(gh run list -R $R --workflow ci.yml --event workflow_dispatch -L 1 --json databaseId --jq '.[0].databaseId')
gh run watch $RUN -R $R --interval 30 >/dev/null 2>&1 || true
[ "$(gh run view $RUN -R $R --json conclusion --jq .conclusion)" = success ] || { echo "main CI failed: no tag"; exit 1; }
$K/checked_post.sh $NOTES true   # lint + no local path before anything is public
git tag -a $V -m "$V" "$SHA" && git push -q origin $V
$K/checked_post.sh $NOTES gh release create $V -R $R --title $V --verify-tag --notes-file $NOTES | tail -1
gh api -X POST repos/$R/git/refs -f ref=refs/heads/release/$MINOR -f sha="$SHA" --jq .ref
python3 $K/apply_settings.py $R .github/settings.yml | grep "$MINOR"
M=$(gh api repos/$R/milestones --jq ".[]|select(.title==\"$V\")|.number"); gh api -X PATCH repos/$R/milestones/$M -f state=closed --jq .state
# binaries (drop this block for repos without release assets)
sleep 30; B=$(gh run list -R $R --workflow release-binaries.yml -L 1 --json databaseId --jq '.[0].databaseId')
gh run watch $B -R $R --interval 30 >/dev/null 2>&1 || true
mkdir -p $S/bin-$V && cd $S/bin-$V && gh release download $V -R $R -p "*aarch64-apple-darwin" -p SHA256SUMS --clobber
grep aarch64 SHA256SUMS | shasum -a 256 -c
chmod +x ./*aarch64-apple-darwin; ./*aarch64-apple-darwin --version
gh release view $V -R $R --json body --jq .body | head -3
