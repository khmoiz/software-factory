# Repeat mistakes go into code, and round mechanics that cost rounds

Read before each review round and before triaging a CHANGES verdict.

## Owner rule (pstack "encode lessons in structure")

Owner: "such cases go into code for consistency and are fixed in place." A mistake class seen two times (reviewer false block, worker miss, brief defect, process slip) gets a code check in the same session. A ticket or a tracking note alone is not enough.

1. Log the first case in DECISIONS-AWAY, so the second case is seen as a repeat.
2. On the second case: log a base decision, brief a worker at once (ponytail full), review, merge.
3. Put the fix in the shared tool (software-factory script, check or template) with a test that fails on main. A sentence in a brief is not a fix.
4. When code owns a rule, take the judgement out of the reviewer brief. The reviewer names a miss as a Follow-up, never a Blocker. Otherwise judgement and code disagree and reviewers false-block.
5. Every check error names the fix: all valid forms and any hidden rule. Examples: `Fixes-PR: #N` or `Fixes-PR: none`, alone on the line; a `Skipped:` line needs `Reason:`. An error that names one form trips the next author, the orchestrator too.

## Round mechanics

- The CI gate is the authority on required roles. Check the role list every round, not only round 1: a fix push can grow the diff past the small-diff limit and add roles. On `role X: missing`, brief role X on the current head; do not override.
- A code push after a PASS makes that PASS stale: re-run every role that passed on an older head. A PR-body-only edit keeps them.
- The PR scope line drives alignment: `Refs #N` makes it check every acceptance item of ticket N. For work from an owner chat rule write `Refs: owner rule Rn (from chat)`. For a ticket in another repo pass `--issue OWNER/NAME#N` to fill_briefs.py so the brief names the right repo.
- A PR that `Refs` a ticket needs one `Done:` or `Skipped: <exact item text> Reason: <why>` line per OPEN acceptance item, or the pr-body check fails.
- Pass a function name to preflight / fill_briefs `--sym`, not a topic word; the map then points reviewers to callers.
- Run the pr-body check locally on a body file before `gh pr edit`: `python3 features/acceptance-checklist/pr_acceptance.py <body> --repo <owner/repo> --title <title>`. It is faster than waiting for CI.

## Live copies drift

The skill's `templates/` and `scripts/` are copies of software-factory `agent-review-gate/`. Sync both after every software-factory merge (the merge queue does it; back up first). A stale script breaks briefs (KeyError on a new template field) or silently skips new checks. Keep a file with skill-only edits out of the sync until it is upstreamed, with a `shortcut:` comment.

## Pin bumps

`pin_drift.py --bump` covers workflow pins and `.github/local-checks.toml` `factory_ref`. Grep both before review. Pins are a release sha with a `# vX.Y.Z` comment.

## Reviewer model per role

Change a role's model only on replay-set evidence: equal catch rate and fewer false CHANGES. Set a re-run point (for example after 20 verdicts) and revert if it does not hold. A low catch rate on both models means the brief or checks are the lever, not the model.
