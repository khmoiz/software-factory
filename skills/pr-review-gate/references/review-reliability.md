# Reviewer reliability

## Verdict line the gate can read
- Line 1 of a review comment is the verdict ONLY: `<role>: PASS` or `<role>: CHANGES`. Details start on line 2. The gate parses line 1 strictly; `UI/UX: PASS. Synthetic db ...` on one line counts as missing, and the merge job stops at `review-gate`.
- Repair: have the same reviewer (delegate_task action continue) post a short new comment with the clean line, then re-run gate and merge.
- `merge_when_green.py` treats a `cancelled` check run as superseded (a newer comment or push restarted the workflow), not failed; a required check left only cancelled keeps the job waiting.

## Do not trust reviewer self-reports
- "Map saved searching: yes" and "callers checked" are claims. Verify from the live transcript (`~/.hermes/cache/delegation/live/<deleg>/task-N.log`: count `tool | ->` lines, see what was opened or run) and from `loopview --hermes --json` (tokens, tools, errors per session).
- A brief that lets the reviewer prove by reading gets shallow PASS reviews (about 5 tool calls) that miss real bugs. A "run the real path" rule alone is not enough either: reviewers then run the binary, but on the happy shapes. What finds the bug blind is the input-list rule now in the template: list every input the diff newly reads (table, column, file, field, env var) and run one input that lacks the newest of them; it must still work as on the base.
- Do not fix a brief by naming the bug's case in the focus line: the orchestrator who writes it already knows the bug, so the brief leaks the answer and the A/B win is biased. Focus lines name a class of input; the input-list rule does the rest.
- Check a "field missing" or "item fails" blocker before routing a fix: grep the code path that writes the field, and look at the reviewer's run input. A run on a fixture with no valid records prints empty rows, so every new field looks absent, and a check of a bare `#N` may have read the wrong repo. When the blocker is false, re-brief the same role with the code pointers and a valid input on a stronger model, and count it as a false CHANGES for that role and model. A model or role change for a reviewer is a review-judgement change: measure it on the replay set (catch rate and false CHANGES per model) before editing `review-rules.toml`.
- A worker is not bound by the reviewer's 2-run budget: it runs every check its ticket items need. Rule on that scope when a reviewer asks for the reviewer limits in worker skills.

## First-pass rate of the review loop
- Owner floor: every loop (card loops and our own PR review loops) passes first time on at least 90% of items; below that the loop is poorly steered and the cause is usually weak briefs or prompts.
- Measure it from outside: `scripts/pr_first_pass.py OWNER/REPO ...` (a PR passes first time when no comment has a `<role>: CHANGES` verdict line). Report the last 20 and all time, plus CHANGES by role: the top rejecting role names the brief to fix first.
- A PR loop with 3 to 5 reviewers is a stricter bar than a card loop with one reviewer: say so when you compare them, but hold both to the same floor.
- An all-time rate hides a bad recent window, and unconfirmed records (done without ack, closed by override) inflate it: quote the recent window first and name the unconfirmed count.
- First pass is never a goal alone (owner rule): removing or weakening reviewers raises it to 100% with no quality. Report it next to the replay catch rate, the false-block rate on clean PRs, and escaped defects (fix PRs that name the PR they fix). A loop is healthy only when all hold. Any change that raises first pass by blocking less (narrower blocker bar, dropped findings, fewer roles) ships only if its blind replay catch rate holds; else revert.

## Plan review before a batch of process changes
- Before building a batch of loop or review changes, run a plan review: an Opus executor with a turn budget assembles evidence (owner requirements, the ranked plan, measured failures, first-pass numbers) and debates with Fable as dissenter (one-shots, about 6 calls max, see Prompt-quality investigation). Output: an ordered change list, each dissent and how it was settled, measured vs guess.
- Split the result into two tracks: plumbing fixes (pins, stale verdicts, setup, data fields) ship now in parallel; changes to how reviewers judge go through the replay set first. A before/after first-pass count over the next ~20 PRs cannot show a 5-10 point gain, so it is not the instrument.
- File each kept item as an issue with run-provable acceptance items; close or re-scope cut items with a one-line reason on the issue.

## A/B harness for a brief change
1. Pick a commit with a known, confirmed blocker (one later fixed in the same PR).
2. Clone, `git fetch origin pull/<n>/head`, check out the bad commit, then hide the fix: `git remote remove origin`, `git branch -D main`, trash `.git/FETCH_HEAD`. Check `git log --all` shows nothing after the bad commit.
3. Give the change as `git diff <merge-base> <bad>` and paste the ticket text into the brief. Forbid gh/GitHub (PR comments reveal the fix). Reviewers write to files, never post.
4. Arms differ by exactly one thing (for example the code map). At least 3 runs per arm; a 3-per-arm run shows only large effects, so say so. Keep the kickoff line identical and neutral in every arm: a kickoff that names the binary to run is itself a treatment and confounds the result.
5. Score from outside: found the blocker (yes/no), tool calls, seconds, tokens, and whether each `Checked:` line names a real run. Build arm briefs with a small script that asserts each replaced line occurs exactly once.
6. A win on one known bug is one data point: before calling a brief rule proven, repeat on a second known bug and run it on a clean PR to count false CHANGES.

## Prompt-quality investigation (weak briefs, low first pass)
- Executor (Opus subagent, hard turn budget) gathers evidence; Fable is investigator, planner, dissenter and reviewer through stateless one-shots: `cd <repo> && hermes -p reviewer-fable chat --query-file <file> --oneshot -Q` (prints the answer, then a `session_id:` line). Ping it once before dispatch. Each query carries the running dialogue summary and pasted evidence (Fable cannot read outside the repo). Log every query and answer in a numbered dialogue file next to the report.
- Best signal is reject reasons grouped by cause, then measured share per cause. The report marks each cause measured or guess, records Fable's dissent, and ends with a re-run plan per fix.
- Validate the fix with the A/B harness above before merging the brief change; ship the rule only after the blind arm wins.

## Where brief rules live
- software-factory is the one source for shared review controls (reviewer brief template, drift check, reusable workflows). Edit the template there first; the live copy under `~/.hermes/skills/.../pr-review-gate/templates/` is what `fill_briefs.py` reads, so a rule that lands only in the factory never reaches reviewers. Until an install step syncs them, change both and `diff` them; a drift check in software-factory must fail when they differ.
- Consumer repos (loopview, monk) keep no copies: they call factory controls pinned by sha or tag, like `uses: khmoiz/software-factory/.github/workflows/reusable-review-gate.yml@<sha>`. A factory fix reaches a repo's CI only when its pin moves, so list pin bumps as follow-ups after a factory release.

## Merge after late verdicts
- When the last PASS lands after CI ran, the old `review-gate` and `report` runs still show failure. Re-run the failed runs (`gh run rerun <id> --failed`) before `merge_when_green.py`, or the merge job stops on the stale result.

## Timing before optimizing
- Before prescribing a query or code restructure for speed, time each part alone and the combined form (sqlite3 `.timer on` with `.output /dev/null`), 3 runs each. A merged single pass that groups by more keys can cost more than two separate aggregates.
- Compare main and branch with interleaved `/usr/bin/time -p` runs and report medians; note the load average, since a loaded host shifts every number.
- Log the measured choice as a base decision so the next worker does not redo it (`cd <repo> && base decision log --domain <d> --decision ... --rationale ... --recall ...`). For an owner-wide rule outside any repo, the global flag goes on the group in its long form: `base decision --global log ...`, or `base learn -g --type commitment --domain owner --text ...` (`log -g` and `decision -g` fail).

## Orchestrator edit pitfall
- Do not write backslash-continued strings (Rust `\` line ends) through a Python heredoc: the escaping doubles the backslash and breaks the line. Use `execute_code` or `patch`, then re-read the changed line.
