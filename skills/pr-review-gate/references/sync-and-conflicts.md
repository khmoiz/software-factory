# Sync `main` into `dev`, and stale PR branches

- Disk: a full disk kills the Hermes gateway (SIGTERM; its own diagnostic cannot write). Every worktree holds a 1-2 GB cargo `target`, and reviewer scratch worktrees add more. Run `scripts/disk_guard.sh` (fails under 20 GB free) before each build, test run or worker dispatch, and put it as the first step of every worker brief. After each merge, run `KEEP="<open worktrees>" scripts/cleanup_merged.sh <repo> <worktree-parent>`: it runs `cargo clean` and removes the worktree of each branch that has a MERGED PR. Never treat "HEAD is an ancestor of origin/main" as merged: a fresh worker branch with no commits passes that test, and its live worktree gets removed under a running worker. If a worktree vanished under a worker: its next `write_file` recreates a plain folder (not a git checkout). Move that folder aside, `git worktree prune && git worktree add <path> <branch>`, copy its files back, `monk snap` the result, and steer the worker to check `git status` and redo any lost write. Delete build output with `cargo clean [--target-dir D]`, never `trash` (Trash keeps the bytes). Scratch build dirs carry a `CACHEDIR.TAG` file.

- A CONFLICTING PR gets no pull_request CI run (GitHub cannot build the merge ref), so `merge_when_green.py` waits forever on required checks that never start. Before each background merge job, read `gh pr view N --json mergeable`; when CONFLICTING, send the worker to merge `main` first. When several approved PRs merge in a row, each later one usually conflicts in CHANGELOG: plan one `main` merge per PR. Start one merge job per PR only: a second job for the same PR races the first.

- Anything that lands on `main` outside a release (a hotfix, another session's docs or branding PR) must reach `dev` before the next release PR, or the release PR conflicts. Check with `git log origin/dev..origin/main --oneline`.
- No conflicts and docs only: merge (below) on a `chore/sync-main-N` branch, PR into `dev`, merge on green CI without reviewers (the content was already reviewed on `main`).
- Conflicts: `git worktree add ../<repo>-wt/sync -b chore/sync-main origin/dev`, `git merge --no-ff origin/main`, a worker resolves keeping both sides (all tests from both), then PR into `dev` titled `chore: sync main into dev`. Review it with two roles only: software dev (nothing lost from either side, compare `git show origin/main:<f>` / `origin/dev:<f>`) and UI/UX (both features still visible).
- Merge a sync PR with `gh pr merge --merge`, never `--squash`: a squash drops `main`'s commits from `dev`'s ancestry and the release PR conflicts again.
- The same recipe updates a feature PR that GitHub reports as conflicting (`mergeStateStatus` DIRTY): in its worktree `git fetch && git merge origin/<base>`, resolve, build and test, finish the merge (below), push (a fast-forward, no force-push).
- A doc conflict where both sides changed the same line (one PR added a paragraph above a key list, the other added a key to that list): take the new paragraph from the branch and the line from `main`, then grep that both additions survive (`grep -c '<new key>'` and `grep -c '<new example>'`). `merge_after.sh` stops on any non-CHANGELOG conflict, so resolve it by hand, commit with `git commit -i -m "chore: merge main into <branch>" -- <file>`, run the full suite, push, then rerun `merge_after.sh -` for the merge.
- Both sides appended tests at the end of one test file: keep both blocks, then check every function still closes (`cargo fmt --check` fails with "unclosed delimiter" when a marker removal ate a closing brace).
- After each merge, check `mergeable` on every other approved PR before starting its merge job: a shared CHANGELOG `## Unreleased` section makes each later PR conflict. CONFLICTING: the PR's own worker merges the base in (keep all CHANGELOG lines, report any code conflict), then start the job. Only BEHIND: `merge_when_green.py` updates the branch itself. One watcher per PR, and the checks after a code-conflict merge (gate callers, screen captures): see `verdict-triage.md`, Gate and guard pitfalls.
- Right after a sibling PR merges, `mergeable` reads UNKNOWN for a short time, and a job that only stops on CONFLICTING then fails with `add the --auto flag`. Chain jobs: wait until the earlier PR is MERGED, poll `mergeable` until it is MERGEABLE or CONFLICTING, and only then start the merge.
- Several open PRs touch the same files: merge the others first, then resolve the conflicted one ONCE against the final base. If you started resolving too early, `git merge --abort` and wait; each sibling merge would bring the same conflicts back.

## Finishing a merge under guard G8
G8 blocks `git commit` without a pathspec, and git rejects a pathspec during a merge. Finish with the merge command itself, which G8 allows and which runs the repo hooks:
```
git add -- <each resolved path>
GIT_EDITOR=true git merge --continue
git log -1 --format='%h %s'   # must show the new merge commit
```
Never build the commit with `git write-tree` / `git commit-tree`: it skips the pre-commit hook, and the owner treats any way around the hooks as a breach. A clean `git merge origin/<base>` commits by itself. Do not try `git reset --hard` or `git stash` to tidy the worktree (blocked); remove it with `git worktree remove --force` after the PR merges.

Append-only manifest files (schema locks): resolve a conflict by keeping every line from both sides, then run the repo's append command. Prove it: `git diff -U0 origin/<base> -- <lock> | grep -c '^-[^-]'` prints 0.

A merge commit pushed after the reviews makes the gate drop every PASS ("PASS before last push"). `gh pr update-branch` and the watcher's own branch update count as that push too. Before the override, prove the PR's own diff is unchanged: `git log --format='%h %s' <reviewed-sha>..<head>` shows only the merge and main's commits, and `git diff $(git merge-base origin/<base> <head>) <head> --stat` lists the same files. When the merge changed no PR code (conflicts only in docs, or kept both sides), post `Orchestrator: gate override all roles passed on <sha>. The only later commit is the merge of main (<sha>). It changed no code. <N> tests pass.`, re-run the `review-gate` workflow, then start the watcher.

## Stranded fix on a moved branch
Never tell a worker to rebase a pushed PR branch: the guard blocks `--force-with-lease`. If only a fix commit is stranded: `git checkout -b ff origin/<branch> && git cherry-pick <sha> && git push origin HEAD:<branch>` (fast-forward).

## Golden test
A golden test of the default output (`--demo --plain` saved from `dev`, clock line masked) catches a merge that silently changes the old path; add one in the first feature PR that touches the default view. Tests that read user config (`~/.config/...`) must point the config env var at a missing path, or a developer's real file changes the golden output.
