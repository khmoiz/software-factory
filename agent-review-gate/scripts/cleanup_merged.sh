#!/bin/bash
# cleanup_merged.sh <repo_dir> <worktree_parent>: for each worktree whose branch has a MERGED PR,
# delete its build output (cargo clean, a real delete; `trash` frees nothing) and remove the worktree.
# Skips dirty worktrees and any folder named in KEEP (space separated), e.g. KEEP="social".
repo=${1:?repo dir}; parent=${2:?worktree parent}
cd "$repo" || exit 1
git fetch -q --prune origin
for wt in "$parent"/*/; do
  wt=${wt%/}; name=$(basename "$wt")
  case " $KEEP " in *" $name "*) continue;; esac
  br=$(git -C "$wt" rev-parse --abbrev-ref HEAD 2>/dev/null) || continue
  # merged = a PR for this branch is MERGED. Not "HEAD is in origin/main": a fresh worker branch with
  # no commits yet passes that test, and its live worktree was removed once.
  state=$(gh pr list --head "$br" --state merged --json number --jq 'length' 2>/dev/null)
  if [ "${state:-0}" -gt 0 ]; then
    [ -n "$(git -C "$wt" status --porcelain)" ] && { echo "skip dirty $name"; continue; }
    (cd "$wt" && cargo clean -q 2>/dev/null)
    git worktree remove "$wt" && echo "removed $name ($br)"
  fi
done
# Scratch review clones pr-<repo>-<n>[-<role>]: once the PR is merged or closed, delete build output and the folder.
# shortcut: owner fixed to khmoiz, upgrade when a repo under another owner gets a scratch clone
scratch=${PR_SCRATCH:-$HOME/.hermes/cache/scratch}
sreal=$(cd "$scratch" 2>/dev/null && pwd -P)
for d in "$scratch"/pr-*/; do
  d=${d%/}; name=$(basename "$d")
  # A symlink can point at a folder outside scratch: never delete through it.
  [ -L "$d" ] && continue
  real=$(cd "$d" 2>/dev/null && pwd -P) || continue
  case "$real" in "$sreal"/*) ;; *) continue ;; esac
  [[ $name =~ ^pr-(.+)-([0-9]+)(-[A-Za-z0-9]+)?$ ]] || continue
  srepo=${BASH_REMATCH[1]}; num=${BASH_REMATCH[2]}
  st=$(gh pr view "$num" --repo "khmoiz/$srepo" --json state --jq .state 2>/dev/null)
  case "$st" in MERGED | CLOSED) ;; *) continue ;; esac
  [ -f "$d/Cargo.toml" ] && (cd "$d" && cargo clean -q 2>/dev/null)
  "${TRASH_CMD:-trash}" "$d" && echo "scratch removed $name ($st)"
done
df -h "$HOME" | awk 'NR==2 {print $4" free"}'
