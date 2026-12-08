# Repeat mistakes go into code (owner rule, pstack)

- A mistake class seen twice (a reviewer false block on the same topic, a field a worker forgets in pin bumps, a brief that points at the wrong ticket repo) goes into code in the same session: a check whose error text names the fix, plus a test that fails on main. Tracking it on a ticket alone is not enough. Then take that judgement out of the reviewer brief (the check owns it; a miss is a Follow-up), so reviewers stop blocking on it.
- First occurrence: log it in DECISIONS-AWAY with the trigger for the code fix ("if X happens again"). Second: dispatch the code fix at once, before the next round.
- Every check error names ALL valid forms. An error naming only `#N` when `none` is valid, or saying "no line" when the line exists but lacks `Reason:`, causes a second failed round.
- `pr-body` acceptance check: a `Skipped:` line needs `Reason: <why>`; `Fixes-PR: #N` or `Fixes-PR: none` stands alone on its line (the why goes on the next line); a fix-titled PR must carry one. Run `features/acceptance-checklist/pr_acceptance.py <body> --repo R --title T` locally before `gh pr edit`.
- Cross-repo tickets in briefs: `fill_briefs.py --issue OWNER/NAME#N` (pin bumps cite the factory ticket).

## Live copies drift
- The live skill scripts (`scripts/fill_briefs.py`, `preflight.py`, ...) copy the factory's `agent-review-gate/scripts/`. Sync them after every factory merge together with the template (the scratch merge queue does it, with backups). A stale copy ran old logic and crashed on a new template field.
- To audit the whole setup (profiles, skills, plugins, hooks, scripts, cron) against the factory repo, compare by NAME only; never read `~/.hermes/agent-hooks` (owner-only). Third-party and job-hunter items go to a manifest, not into the repo.

## Gate roles
- The gate status line names only the FIRST missing role plus "(+N more in the job log)". Read the job log (or `gate.py --roles-only`) before reporting which roles are missing.
- Brief roles come from triage EVERY round: a fix push can grow the diff past the small-diff limit and add roles.
