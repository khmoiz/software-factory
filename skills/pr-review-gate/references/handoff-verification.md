# Verify a worker handoff before review

Workers' self-reports are often wrong in small ways that waste a review round. Check these before dispatching reviewers.

- Files the worker says it wrote (PR body files, notes): `ls -l` them. A worker reported `pr-*-body-r2.md` written when it did not exist. Brief: "write the file, `ls -l` it, then post".
- Screenshot PNGs: compare file times with the last commit (`ls -lT`). A worker re-captured the tmux `.txt` but left PNGs from the earlier render. Re-render with `~/.hermes/cache/scratch/txt2png.py <dir>` (draws the .txt captures with Menlo) and put "PNG times newer than your commit" in the brief.
- Test totals: re-run `cargo test --locked --no-fail-fast | grep '^test result' | awk '{p+=$4;f+=$6} END{print p,f,NR}'` when a count looks off (one worker reported 278 instead of 623 and put it in the PR body).
- A local pass is not a CI pass: check `gh pr checks <N>` on the pushed head before trusting "N tests OK". macOS-only commands (`df -g`, BSD `sed -i ''`) pass locally and fail on the Linux runner. Brief: "report the CI result per job, not only the local run".
- A reviewer PASS on a code PR that took well under a minute only read the diff. Accept it only when the worker already proved each new test fails without its fix; otherwise ask that role to run the tests.
- After every review batch, run `git worktree list` and `git branch --list 'pr*'` in the repo: a reviewer whose command approval lapsed leaves its scratch worktree, branch and files. Remove them (`git worktree remove`, `git branch -D`, `trash`) before the next wave.
- Real-data numbers that look impossible (a percent error > 100, a negative rate) mean a method bug: send it back before review.
- A merge-conflict resolution that rewrites reviewed code (e.g. switches to a new shared helper) gets a one-role merge check on just that diff; a branch-update override does not cover it.
- After a conflict touching `src/ui.rs`, run the merged build in tmux at 80 and 120 columns and read the changed line yourself.

# loopview CI and release facts

- CI on a push to `main` and on PRs runs Ubuntu only. Windows and macOS run only in the release check. For an OS-specific change, run `gh workflow run ci -R khmoiz/loopview --ref <branch>` and wait for all three before merge.
- `procs::list()` returns None on Windows (no `ps`); a test that needs a process list must be `#[cfg(unix)]`. Check this before blaming MSYS `ps`.
- The MCP reply wraps JSON in a string, so the release check greps `schema_version[^0-9]*1`, not `"schema_version":1`.
- Release script template: `~/.hermes/cache/scratch/release_lv_0130.sh` (stops on any failed gate; tags only the verified merge sha). If a fix PR lands after the release PR merged but before the tag, re-run it with the fix PR's number, head and CI run id.
- Long chained commands with `$VAR` paths can trip the guard's recursive-delete rule falsely; split them into one command per call with literal paths.
- pr-review-gate SKILL.md is at the 100,000-character limit: new lessons go in references/ files, not SKILL.md.
