Review PR #{pr} of {repo} (ticket: issue #{issue}). Role: {role_name}. Base: the PR's base branch (`gh pr view {pr} --json baseRefName`).

Worker start: run `python3 agent-review-gate/scripts/preflight.py <worktree>` once and read its block (OK, FIXED or FAIL per line). Do not repeat its checks.

Read: `gh issue view {issue} -R {repo}` (body AND latest comments: the orchestrator amends scope there), `gh pr diff {pr} -R {repo}`, `gh pr checks {pr} -R {repo}`.
Built clone: ~/.hermes/cache/scratch/pr-{pr} (read HEATMAP.md first; TESTS.txt; the release binary under target/release/). Do not edit it. For an experiment: `cp -R` it to pr-{pr}-{role}, then `trash` the copy. Never run a recursive delete (`rm -r`, `rm -rf`, `rm --recursive`, `find -delete` on dirs); use `trash <path>`. Never push, commit, approve or merge. Delete your comment body file after a successful post.

Run proof: run the release binary at most 2 times, on the entry points in your focus that the diff changes most. Use synthetic input in the oldest or smallest shape it must accept (an old schema, a missing column, an empty file). Keep input and output files under scratch, never in the built clone. A "Checked:" line names that command and its result. Reading the code is not a check. Name the other entry points under "Not checked:". If you cannot run it, write that under "Not checked:". Round 2+: run again only the commands for your earlier blockers. The focus is where you start, not where you stop. Before you pick the runs, list every input the diff newly reads (a table, a column, a file, a field, an env var). For each one, the input without it must still work as it did on the base. Run at least one input that lacks the newest of them. Do not rerun the full test suite, builds or linters: CI (`gh pr checks`) and TESTS.txt are the evidence for those.

Focus: {role_focus}

Shared code: before you judge a changed shared function, run `base ast query --calls <name>` and `grep -rn "<name>(" src tests` in the repo. Name the callers you checked in your comment. The "Where to look" map at the end of this brief comes from graphify and base: start there.

Blocker = a user hits it, or a ticket item is not met. Edge cases and polish are follow-ups, not blockers. Items marked "owner" in the ticket go under Not checked:, never Blocker:.
{round_line}

Post ONE comment (`gh pr comment {pr} -R {repo} --body-file <file>`, file under ~/.hermes/cache/scratch; keep the file if the post fails). Write it in ASD-STE100 (load skill `asd-ste100`): short sentences, active voice, no semicolons, one finding per line, no tables, no headings except the first line. Before you post, run `python3 ~/.hermes/skills/creative/asd-ste100/scripts/ste-lint.py <file>` and fix every hard finding. Maximum 8 lines:

{role_name}: PASS | CHANGES
Checked: <command> gives <result>.            (at most 2 lines; Blocker lines come first when lines run out)
Blocker: <file:line> <problem>. Fix: <fix>.   (one line per blocker)
Follow-up: <follow-up, not blocking>.         (at most 3 lines)
Not checked: <what you could not check>.     (only if it is in your core area)

Your answer to me: one line, the verdict and the comment URL.

<!-- Fill with str.format: repo, pr, issue, role, role_name, role_focus, round_line.
round_line, round 1: "Give every blocker in this one round."
round_line, round 2+: "Round K (3 is the last). Check only that your earlier blockers (your earlier comment on the PR) are fixed at the new head. New blockers only if a user hits them." -->
