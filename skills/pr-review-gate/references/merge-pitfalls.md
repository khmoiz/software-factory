# Merge pitfalls

- `gh pr checks --required` lists only checks that exist. When workflows never start (GitHub Actions incident), it shows only `review-gate` and looks green. Compare against branch protection's `required_status_checks.contexts` and the head's check-runs plus statuses. Watcher: `~/.hermes/cache/scratch/merge_pr.py REPO PR "SUBJECT" [AFTER_PR]` (may be pruned; rebuild from this rule).
- Strict branch protection: after one PR merges, the next is BEHIND. Merge in order through one serial queue per repo; overrides after an unreviewed push, and the PR-body acceptance-line rules, are in `worker-briefs.md` (sections Posting and PR body: acceptance lines).
- A repo's gate workflow pin decides staleness rules. Gates before software-factory v0.8.0 treat an update-branch merge as new code and make verdicts stale: post `Orchestrator: gate override base update only (...)`, then bump the pin.
- Two PRs that touch the same scripts can each pass and still break together (a fixture missing a new key). After update-branch, read the failed test before overriding.
- When GitHub drops PR events, close/reopen and empty commits may not help. Check githubstatus.com, then wait; never admin-merge.
- software-factory has three copies of ste-lint.py (baseline/hooks, skills/asd-ste100/scripts, and the local skill). Keep them `cmp`-identical, and list each repo copy in the pyproject `ruff format` exclude.
- Comment-triggered gate runs (issue_comment) use the workflow on main, so a PR that bumps the factory pin is judged by the old gate. Post a one-line override that names why.
- Run watchers with `python3 -u`: buffered output hides where a background watcher is stuck. Re-check BEHIND inside the wait loop, not only at start.
- loopview PR CI runs on Ubuntu only; Windows and macOS run in the release check. Before a release, or for test/platform changes, run `gh workflow run ci --ref <branch>`: a Unix-only test broke the v0.13.0 release this way.
- `gh pr update-branch` fails on a conflict, and the watcher then waits to timeout. Check `mergeStateStatus` DIRTY and send the worker a normal `git merge origin/main`. PRs touching CHANGELOG, AGENT-GUIDE, schemas or `v1.lock` conflict with each other: merge one at a time.
- A commit guard that requires `git commit -- <paths>` blocks finishing a conflicted local merge (git refuses a partial commit during a merge). Instead `git merge --abort`, edit the branch so its change no longer touches main's hunk (two list rows added at the same spot: put yours at another place, at least one unchanged line apart), commit with the path, and prove it with `git merge --no-commit --no-ff origin/main` (must say it went well) then `git merge --abort` before pushing.
- A conflict resolution can change reviewed code (e.g. switch to a new shared helper). Get a short review of only the merge diff before the override.
- Workers sometimes report a body file that does not exist, or leave stale screenshots. `ls -l` files and compare PNG times with the commit before posting or reviewing.
- MCP replies escape JSON inside a string: grep `schema_version[^0-9]*1`, not `"schema_version":1`.
- Agents cannot read or edit hook config (guard G17), even in comment text that names hook paths: post such comments with `--body-file`. The recursive-delete guard works only after the owner wires it (software-factory #22 steps).
