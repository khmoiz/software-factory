# Pause and resume a PR wave (owner steps away, battery, network)

## Pause (owner says pause, or battery/network is about to go)
1. Stop every running child: `delegate_task(action='list')`, then `action='stop'` per id. Keep the ids: a stopped child can be resumed with `action='continue'` and keeps its context.
2. Do not start merge watchers or new workers. A running merge job fails safe (no merge without green checks).
3. Kill `caffeinate` when the owner asks (`pkill caffeinate`, then `pgrep caffeinate` to prove it).
4. Report per worktree: `git -C <wt> log -1 --format=%h` and `git status --porcelain | wc -l`, plus `gh pr list --state open`. Say plainly which fixes are uncommitted and which have PRs. A stopped child's partial output and orphaned process tails show its last state (for example a failing test run): pass that into the resume message.

## Resume (owner says continue)
1. `caffeinate -dimsu` as a background process with persist_on_release, then prove it with `pgrep`. Run `disk_guard.sh`.
2. `continue` each stopped child with: its worktree path, "read `git status` and `git diff --stat` first", the step it was on (from its partial output), and any failure its last run showed (find the cause before going on).
3. After a network loss, a child that "failed" may have committed and only lost the push. Before re-dispatching, check each worktree (`git worktree list`, then `git log --oneline origin/<branch>..HEAD` or `main..HEAD` when the branch was never pushed). Push what is there, open the PR, and send reviewers instead of a new worker. A ticket number that `gh pr view` cannot resolve is an issue with no PR yet.
4. Workers that build in parallel can see timing tests fail from load. Before calling a test flaky, have a reviewer run it alone 5 times.
