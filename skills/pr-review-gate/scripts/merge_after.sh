#!/bin/bash
# merge_after.sh <wait_pr|-> <pr> <worktree> <branch> <squash title> [issue]
# Env: REPO (owner/name, default khmoiz/loopview), MAIN_REPO and WT_ROOT for cleanup_merged.sh.
# Wait for <wait_pr> to leave OPEN, merge origin/main into the worktree, auto-resolve only
# CHANGELOG.md (keep both sides) and Cargo.lock (take main's, let cargo add this branch's lines),
# run the tests, push, then merge_when_green. Any other conflict stops.
# shortcut: CHANGELOG/lock auto-resolve; drop the CHANGELOG part once the repo uses changelog fragments (changelog.d/).
set -u
R=${REPO:-khmoiz/loopview}; W=$1; N=$2; WT=$3; BR=$4; T=$5; I=${6:-}
S=$(cd "$(dirname "$0")" && pwd)
MR=${MAIN_REPO:-$HOME/Desktop/personal_coding/loopview}; WR=${WT_ROOT:-$HOME/Desktop/personal_coding/loopview-wt}
if [ "$W" != "-" ]; then
  until [ "$(gh pr view "$W" -R "$R" --json state --jq .state)" != OPEN ]; do sleep 60; done
  echo "#$W $(gh pr view "$W" -R "$R" --json state --jq .state)"
fi
cd "$WT" || exit 1
git fetch -q origin
if ! git merge-base --is-ancestor origin/main HEAD; then
  # dogfood monk when installed: save uncommitted work before the merge touches the tree
  command -v monk >/dev/null && monk snap --event pre-merge --next "merge origin/main, test, merge PR #$N" 2>&1 | head -1
  if ! git merge --no-ff --no-commit origin/main >/dev/null 2>&1; then
    for f in $(git diff --name-only --diff-filter=U); do
      case "$f" in
        CHANGELOG.md) sed -i '' -e '/^<<<<<<< /d' -e '/^=======$/d' -e '/^>>>>>>> /d' CHANGELOG.md ;;
        Cargo.lock) git show origin/main:Cargo.lock > Cargo.lock ;;
        *) echo "STOP: conflict in: $f"; git merge --abort; exit 0 ;;
      esac
    done
  fi
  # A clean git merge can still list one dependency twice when both sides added it (invalid TOML).
  if [ -f Cargo.toml ]; then
    d=$(grep -oE '^[A-Za-z0-9_-]+ *=' Cargo.toml | sort | uniq -d)
    [ -n "$d" ] && { echo "STOP: duplicate Cargo.toml keys: $d"; git merge --abort; exit 0; }
    cargo metadata --format-version 1 >/dev/null 2>&1 || { echo "STOP: cargo metadata failed"; git merge --abort; exit 0; }
  fi
  # A resolve that leaves conflict markers must never be committed.
  if git grep -nE '^(<<<<<<< |>>>>>>> )' -- '*.md' '*.rs' '*.toml' >/dev/null; then echo "STOP: conflict markers left"; git merge --abort; exit 0; fi
  git add -u -- CHANGELOG.md Cargo.lock 2>/dev/null
  GIT_EDITOR=true git merge --continue >/dev/null 2>&1 || git commit -q -i -m "chore: merge main into $BR" -- CHANGELOG.md Cargo.lock
  echo "merged main: $(git log --oneline -1)"
  "$S/disk_guard.sh" || exit 0
  r=$(cargo test --locked -q 2>&1 | grep -E '^test result' | awk '{p+=$4; f+=$6} END {print p, f}')
  echo "tests passed/failed: $r"; [ "${r#* }" = "0" ] || { echo "STOP: failures"; exit 0; }
  git push -q origin "$BR" 2>&1 | tail -1
  sleep 30
fi
gh run rerun "$(gh run list -R "$R" --branch "$BR" --workflow review-gate.yml --limit 1 --json databaseId --jq '.[0].databaseId')" -R "$R" >/dev/null 2>&1
sleep 40
python3 -u "$S/merge_when_green.py" "$R#$N=$T (#$N)" 2>&1 | tail -3
echo "#$N $(gh pr view "$N" -R "$R" --json state --jq .state)"
[ -n "$I" ] && echo "#$I $(gh issue view "$I" -R "$R" --json state --jq .state)"
KEEP="social prt" "$S/cleanup_merged.sh" "$MR" "$WR" | tail -2
