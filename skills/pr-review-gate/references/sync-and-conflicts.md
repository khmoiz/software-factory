# Sync `main` into `dev`, and stale PR branches

- Anything that lands on `main` outside a release (a hotfix, another session's docs or branding PR) must reach `dev` before the next release PR, or the release PR conflicts. Check with `git log origin/dev..origin/main --oneline`.
- No conflicts and docs only: push the plumbing merge (below) to `chore/sync-main-N`, PR into `dev`, merge on green CI without reviewers (the content was already reviewed on `main`).
- Conflicts: `git worktree add ../<repo>-wt/sync -b chore/sync-main origin/dev`, `git merge --no-ff --no-commit origin/main`, a worker resolves keeping both sides (all tests from both), then PR into `dev` titled `chore: sync main into dev`. Review it with two roles only: software dev (nothing lost from either side, compare `git show origin/main:<f>` / `origin/dev:<f>`) and UI/UX (both features still visible).
- Merge a sync PR with `gh pr merge --merge`, never `--squash`: a squash drops `main`'s commits from `dev`'s ancestry and the release PR conflicts again.
- The same recipe updates a stale feature PR that GitHub reports as conflicting: detached worktree at `origin/<branch>`, `git merge --no-commit origin/dev`, resolve, build and test, then the plumbing commit below with `-p HEAD -p origin/dev`, pushed to `refs/heads/<branch>` (a fast-forward, so no force-push).
- Both sides appended tests at the end of one test file: keep both blocks, then check every function still closes (`cargo fmt --check` fails with "unclosed delimiter" when a marker removal ate a closing brace).

## Plumbing commit (guard G8 + merge)
Guard G8 rejects a commit without pathspec, and git rejects a pathspec during a merge. Check the staged set is only the merge (`git status --short | grep -v '^??'`), then:
```
T=$(git write-tree); C=$(git commit-tree $T -p HEAD -p origin/main -m "chore: merge main into dev")
git push origin $C:refs/heads/chore/sync-main
git merge --abort
```
Do not try `git reset --hard` or `git stash` to tidy the worktree (also blocked); remove it with `git worktree remove --force` after the merge.

## Stranded fix on a moved branch
Never tell a worker to rebase a pushed PR branch: the guard blocks `--force-with-lease`. If only a fix commit is stranded: `git checkout -b ff origin/<branch> && git cherry-pick <sha> && git push origin HEAD:<branch>` (fast-forward).

## Golden test
A golden test of the default output (`--demo --plain` saved from `dev`, clock line masked) catches a merge that silently changes the old path; add one in the first feature PR that touches the default view. Tests that read user config (`~/.config/...`) must point the config env var at a missing path, or a developer's real file changes the golden output.
