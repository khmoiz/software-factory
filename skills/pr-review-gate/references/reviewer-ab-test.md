# A/B test of a reviewer brief aid (code map, preflight, a new brief line)

Use when the owner asks whether a brief aid helps, or when reviewers keep saying it does. Self-reports do not count.

## Setup
1. Pick a merged PR with a KNOWN blocker that real reviewers found at an earlier head. Ground truth = that blocker.
2. Clone the repo into scratch and get the earlier head. A squash-merged branch is gone: `git fetch origin pull/<n>/head`, then `git checkout <sha>`.
3. Hide the fix from the reviewers: `git remote remove origin`, `git branch -D main`, `trash .git/FETCH_HEAD`. Check `git log --all --oneline | head` shows nothing after the reviewed head.
4. Build the release binary and sync the base index (`base sync --ast --yes`) in the clone.
5. Make two briefs from the real round-1 brief with a small Python script: arm A keeps the aid, arm B drops it AND every sentence that points to it (assert the aid's heading is absent in B). Replace GitHub reads with the local diff (`git diff <merge-base> <head>`) and the ticket text inline. Say: do not use gh or GitHub, do not post, write the review to `ab-out-<arm><n>.md`.
6. Dispatch 3 or more per arm, same model as the real role, in one batch.

## Measure from outside
- Found: the output file names the blocker (grep a key word of it).
- Effort: tool calls (`grep -c ' tool  *| ->'` in each live transcript), time (transcript first and last stamps), tokens (loopview on the child sessions).
- Claims: compare each "map helped" or "callers checked" line with what the transcript shows the agent opened.

## Read the result
- Both arms equal: the aid shows no gain at this sample size. Say so, with the numbers.
- Both arms miss a blocker the real reviewers found: the replay brief is thinner than the real one (no CI results, no issue thread, no live run on real data). Compare the briefs before you judge the aid, and say the test is not valid yet.
- Report a small sample (3 per arm) as "no clear gap", never as proof of no effect.
