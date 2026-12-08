#!/usr/bin/env bash
# Patch release vX.Y.Z from a metadata-only release PR into release/vX.Y.
# Copy, set the four variables, `bash -n`, then run in the background with notify.
# Merges the PR, proves all-OS CI and the secret scan on the merge sha ON the release branch, then tags THAT sha.
# Stops on any failed gate. After the tag: a sync PR from a branch of main with `git merge <tag sha>`.
set -euo pipefail
R=OWNER/REPO; V=vX.Y.Z; PR=NNN; B=release/vX.Y
HEADBR=chore/release-vX.Y.Z; BIN=BINNAME
S=$HOME/.hermes/cache/scratch; NOTES=$S/notes-$V.md; P=$HOME/.hermes/skills/software-development/pr-review-gate/scripts
stop() { echo "STOP: $*"; exit 1; }

# 0. The PR targets the release branch, and the all-OS CI on its CURRENT head is green (read at run time).
[ "$(gh pr view $PR -R $R --json baseRefName --jq .baseRefName)" = "$B" ] || stop "PR base is not $B"
HEAD=$(gh pr view $PR -R $R --json headRefOid --jq .headRefOid)
PRCI=$(gh run list -R $R --workflow ci.yml --commit "$HEAD" -L 1 --json databaseId --jq '.[0].databaseId')
[ -n "$PRCI" ] || stop "no CI run on the PR head"
gh run watch "$PRCI" -R $R --interval 30 >/dev/null 2>&1 || true
[ "$(gh run view "$PRCI" -R $R --json conclusion --jq .conclusion)" = success ] || stop "PR head CI not green"

# 1. Merge (the override comment must already be posted).
gh run rerun "$(gh run list -R $R --branch $HEADBR --workflow review-gate.yml --limit 1 --json databaseId --jq '.[0].databaseId')" -R $R >/dev/null 2>&1 || true
sleep 40
python3 -u $P/merge_when_green.py "$R#$PR=chore(release): $V (#$PR)"
[ "$(gh pr view $PR -R $R --json state --jq .state)" = MERGED ] || stop "not merged"
SHA=$(gh pr view $PR -R $R --json mergeCommit --jq .mergeCommit.oid); echo "merge $SHA"
[ "$(gh api repos/$R/branches/$B --jq .commit.sha)" = "$SHA" ] || stop "$B moved past the release merge"

# 2. All-OS CI on the exact merge sha, on the release branch.
gh workflow run ci -R $R --ref $B; sleep 20
RUN=$(gh run list -R $R --workflow ci.yml --event workflow_dispatch --branch $B --commit "$SHA" -L 1 --json databaseId --jq '.[0].databaseId')
[ -n "$RUN" ] || stop "no CI run for $SHA"
gh run watch "$RUN" -R $R --interval 30 >/dev/null 2>&1 || true
[ "$(gh run view "$RUN" -R $R --json conclusion --jq .conclusion)" = success ] || stop "release branch CI failed: no tag"

# 3. Secret scan push run on the exact sha (secrets.yml must list release/** under on.push.branches).
SEC=""
for i in $(seq 1 30); do
  SEC=$(gh run list -R $R --workflow secrets.yml --event push --branch $B --commit "$SHA" -L 1 --json databaseId --jq '.[0].databaseId // empty')
  [ -n "$SEC" ] && break; sleep 10
done
[ -n "$SEC" ] || stop "no secret scan push run for $SHA"
gh run watch "$SEC" -R $R --interval 20 >/dev/null 2>&1 || true
[ "$(gh run view "$SEC" -R $R --json conclusion --jq .conclusion)" = success ] || stop "secret scan failed: no tag"

# 4. Tag, release, milestone. No branch creation and no settings step: release/vX.Y already exists.
$P/checked_post.sh $NOTES true
git fetch -q origin
git tag -a $V -m "$V" "$SHA" && git push -q origin $V
[ "$(gh api repos/$R/commits/$V --jq .sha)" = "$SHA" ] || stop "tag points elsewhere"
$P/checked_post.sh $NOTES gh release create $V -R $R --title $V --verify-tag --notes-file $NOTES | tail -1
M=$(gh api "repos/$R/milestones?state=all" --jq ".[]|select(.title==\"${V}\")|.number")
[ "$(gh api repos/$R/milestones/$M --jq .open_issues)" = 0 ] || stop "milestone has open issues"
gh api -X PATCH repos/$R/milestones/$M -f state=closed --jq .state

# 5. Binaries: prove the host asset.
sleep 30
BR=$(gh run list -R $R --workflow release-binaries.yml --commit "$SHA" -L 1 --json databaseId --jq '.[0].databaseId')
gh run watch "$BR" -R $R --interval 30 >/dev/null 2>&1 || true
mkdir -p $S/bin-$V && cd $S/bin-$V && gh release download $V -R $R -p "$BIN-$V-aarch64-apple-darwin" -p SHA256SUMS --clobber
grep aarch64-apple-darwin SHA256SUMS | shasum -a 256 -c
chmod +x $BIN-$V-aarch64-apple-darwin && ./$BIN-$V-aarch64-apple-darwin --version
echo "RELEASE $V DONE at $SHA (next: sync PR into main)"
