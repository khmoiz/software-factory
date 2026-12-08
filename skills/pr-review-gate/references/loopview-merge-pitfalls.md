# loopview merge pitfalls

- PR CI runs Linux only; Windows and macOS run first in the release check. For a platform-sensitive change, run `gh workflow run ci -R khmoiz/loopview --ref <branch>` before merge, so a Windows failure does not stop a release.
- Check worker claims before you act on them. Workers reported body files that did not exist, PNGs older than the fix, and green tests next to unread logs that showed failures. Look at file times, `ls -l` the body file, and run the named test yourself on the head.
- Several open PRs that touch the same files (src/watch.rs, the schemas, CHANGELOG, AGENT-GUIDE) conflict one after another. Merge them in order; after each merge, send the next worker a `git merge origin/main` brief that names what both sides must keep (the event enum list, lock removed 0). Then check the merged watch.rs and schema yourself before the override.
- `gh pr update-branch` fails on a conflict, and merge_when_green then waits until timeout. Read mergeStateStatus (DIRTY) and send the merge to the worker.
- Override and ruling comments go through ste-lint: a sentence has 25 words at most. Use a list for long scopes.
- A guard can falsely match a chained shell command as a recursive delete. Run each gh step as its own command.
- Release script MCP check: the MCP reply escapes JSON, so search for `schema_version[^0-9]*1`, not `"schema_version":1`.
- Metrics: a number that changes for unexplained reasons (R^2 0.495 -> -0.018, errors above 100 points, a negative burn rate) is a bug signal, not a scale change. Ask the adversarial software dev review (Opus) to find the cause.