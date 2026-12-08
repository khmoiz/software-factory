# Measuring review and loop quality from the outside

Use when the owner asks whether a brief, a code map, a prompt rule or a reviewer mix actually helps, or how a loop's first-pass rate stands. Agents' own claims ("the map saved searching", "Checked: ...") are not evidence until an outside measure agrees.

## First-pass rate of a PR loop
- The review gate keeps the record: every `gate.py` run appends one JSON line (repo, pr, head, round, roles, time, `first_pass`) to `$FACTORY_VERDICTS` (default `~/.local/state/software-factory/verdicts.jsonl`). Fill history once with `gate.py --backfill <owner/repo> [--limit N]`. `scripts/pr_first_pass.py <owner/repo>` is the quick no-file cross-check and must agree with `--backfill --limit 40`.
- A PR passes first time when no review comment's first line is `<role>: CHANGES`. The record must carry that as `first_pass` (true, false, or null when the PR has no PASS/CHANGES verdict at all): the per-role verdicts keep only the newest one, so after a fix round they look like a pass. Readers count true/false, show null as `no verdict: N`, and keep it out of the denominator. Counting no-verdict PRs as passes inflated one loop from 41% to 77%.
- Check any count from the stored file with your own small script, not from the tool's printed summary: the printout and the records disagreed while three reviewers passed the PR on the printout.
- Report all-time and last-20 rates and CHANGES counts per role.
- The owner floor is 90% on every loop. Report every loop side by side (card loops from their own metrics, PR loops from this script), and say how the definitions differ (one reviewer per card vs 3-5 roles per PR).
- A loop's own health threshold below the owner floor is itself a finding.
- First pass never stands alone: removing or softening review raises it with no quality gain. Report it beside the replay catch rate, the false-CHANGES rate on clean cases, and escaped defects (fix PRs that name the PR they fix). A loop is healthy only when first pass meets the floor AND the catch rate holds; a first-pass gain with a falling catch rate is a regression.

## Gate every change to how reviewers judge
- Changes that remove blockers (narrower blocker bar, dropping unreproduced findings, fewer roles) raise first pass by construction. Ship them only after a blind replay of known-bug and clean PRs shows no caught bug is lost; revert otherwise. Plumbing fixes (pins, stale PASS, setup) need no replay and ship in parallel.
- A replay that scores catches by keyword on blocker lines undercounts a catch worded differently: hand-check every scored miss before acting on the rate. When a hand-check finds a scorer defect (bad regex escaping, a box-drawing prefix on Blocker lines), fix the scorer with a test built from the real cached answers, re-score the cache without new model calls, and only then trust any rate.
- Run replay arms on the model the live reviewers use, not the tool's cheapest default: catch rate depends on the model, so a cheap-model result says nothing about the live loop.
- The replay cache stores each reviewer's raw answer and scores it at print time, and its key includes the model and brief version: a cache of scores keeps old results after a scorer fix, and a model-less key mixes arms run on different models.
- Size the case set before trusting a rate: with 5 bug cases one case moves the catch rate 20 points. Grow it to 10+ bug and 5 clean cases from PRs whose bug a reviewer proved (case = pre-fix head, bug hidden, a match pattern tested on one correctly worded blocker in other words and one wrong blocker). Clean cases are PRs that passed every role in round 1 per the verdict file.
- Fixtures built from real reviewer answers carry the local home path and user name: run `private_guard.py` on every fixture before the commit, not only at merge.
- Only the reviewed scorer may score: an unreviewed scorer edit that loosens matching (any line that mentions "Blocker" counts) inflates the catch rate silently. Treat scorer changes like brief changes.
- A reviewer run that exits non-zero or returns an empty answer is an `error`, never a miss: keep it out of the catch rate, do not cache it, count it separately, and never stop a change on it. A crash scored as a miss lowers the catch rate and can revert a good brief.
- A first-pass count on the next ~20 PRs cannot detect a 5-10 point change; do not use it as the A/B instrument.

## A/B test of a brief change
1. Pick a commit with a KNOWN bug that real reviewers caught (ground truth).
2. Clone it under scratch, check out the buggy head, then hide the fix: `git remote remove origin`, trash `.git/FETCH_HEAD`, delete local branches that contain the fix. Squash-merged branches are gone from origin: fetch `pull/<n>/head` to get the old head.
3. Write the briefs by script from one base brief so only the variable differs (map vs no map, old rule vs new rule). Reviewers write to a file, never post, and may not use gh/GitHub. The kickoff line must be the same in all arms and must not name the tool to run.
4. 3 runs per arm on the reviewer's real model, dispatched in parallel.
5. Score from outside: did the output file name the bug (grep), tool calls and time from the delegation transcripts, `Checked:` lines that are real commands. Compare with the real reviewers' transcripts.
6. If an arm wins only because its brief hints at the answer (a focus line written by someone who knew the bug), re-run with a rule that works blind. Ship only the blind winner.
7. Still owed after a win: a second known bug, and a clean PR to count false CHANGES.

## Dispatching a two-model investigation
- Executor (Opus) with a hard turn budget; Fable as investigator, planner, dissenter and reviewer through the one-shot CLI (`hermes -p reviewer-fable chat --query-file F --oneshot -Q`, run from a repo folder). Each call is stateless: the executor pastes the running dialogue and evidence into each query and logs it to a dialogue file. Require at least one dissent on the top cause.
- Ping Fable once before dispatch (a one-line query) so a broken route fails before the budget starts.
- Steer the running executor with each new owner scope rule or new evidence; it applies on its next tool call.
- For a plan review (architecture, loop, workflow), give Fable the owner's requirements file, the ranked plan, the measured failures and first-pass numbers, and ask it to cut, reorder or add and to name the biggest unticketed risk. Adopt the agreed ordered list, close or re-scope tickets it cut with a one-line reason on each, and log the adoption in the away-decisions file.
