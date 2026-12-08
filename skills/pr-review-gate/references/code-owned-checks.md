# Code-owned checks, planning roles, gate pitfalls

## Repeat mistakes go into code (owner rule, pstack)
- A mistake class seen two times (reviewer false block, worker miss, brief defect, confusing check output) is fixed in code in the same session: a check, a script change or a test. Not a ticket, not a brief sentence. Tracking alone does not count. Log a first occurrence in one line so the second is recognised.
- Every check error names the fix (all valid forms, the missing field). An error that names one valid form only, or hides a rule (`Skipped:` needs `Reason:`), is itself a repeat-mistake class.
- When code takes over a judgement (for example the pr-body check owns `Fixes-PR`), remove that judgement from the reviewer brief in the same change, so reviewers can not false-block on it.
- Order: fix brief -> new test fails on main -> review -> merge -> release -> pin bump in consumer repos -> re-install each repo's pre-push stub. Release notes = commit subjects since the last tag (`git log --format=%s <last-tag>..origin/main`, merges dropped); assert the PR you release for is in that list before `gh release create --target <sha>`.
- A model swap for a reviewer role ships only after a replay run: same catch rate, fewer false CHANGES; set a re-check after N verdicts and revert if false CHANGES do not fall.

## Planning roles
- Plans go through the `planner` profile, then the `dissenter` profile, before dispatch. Both are Opus (owner choice) and differ by SOUL role: planner plans and routes, dissenter attacks with cited evidence and is never a gate. Do not borrow reviewer profiles for these roles.
- Call: `hermes -p planner chat -t todo --query-file <brief> --oneshot -Q` (`-t todo` = no file or shell tools; give the evidence packet in the brief), then `-p dissenter` with ONE file holding the planner brief AND the plan (`~/hermes-outputs/plans/dissenter-template.md` + `fill_dissent.py <brief> <plan> <out>` build it) (the dissenter needs the evidence to quote it). Ask the planner for: ordered PR list (items, files, run-provable acceptance), owner questions, biggest risk; ask the dissenter for: point, quoted evidence, smallest change, and the one change to make first. Keep briefs and outputs in `~/hermes-outputs/plans/`. Watch for dissents that only restate the plan (the old reason to use two models).
- Owner questions that the plan raises go to the owner in one clarify form before dispatch; any PR whose scope depends on an answer waits, the rest proceed.
- Dissent points are claims: check each against the brief before acting (a dissenter can cite a ticket or line that is not in the evidence). Take the points that hold; log the ones that do not.
- When a plan proposes new logic for an acceptance item, the worker's first step is to run the item's case on main. If main already passes, close the item with guard tests only (say they pass on main by design); if it fails, stop and report the failing line before writing code.

## Writing briefs that reviewers judge against
- When a brief fixes an output form (a status text, an error message, a line format), give the literal example string, not a positional phrase like "end with +N": reviewers judge against the literal words and block on the other reading.
- A block that comes from the brief's own ambiguity is not a code defect: send a round-2 brief with the author's ruling and the rule it serves, rather than a gate override, and count it as a false CHANGES for the reviewer-model check.
- Install a new role profile: `hermes profile create <name> --clone-from <same-model reviewer> --no-alias`, copy the repo `SOUL.md` over, then a tool-free role check one-shot. Cloning copies hook lines but NOT the owner's hook approvals (`hermes -p <name> hooks list` shows "not allowlisted"), so the guard may not run: ask the owner to approve, and until then run the profile only tool-free (`-t todo`).

## Gate pitfalls
- Gates pinned to an older factory release show only the first missing role plus "(+N more)"; newer gates list every missing role. On an old pin, read the job log for the full list before telling anyone which role is missing.
- A push between rounds can grow the diff past a triage size limit, so the gate wants more roles later. Build every round's briefs from triage on the current head; never reuse the round-1 role list.
- `fill_briefs.py --issue OWNER/NAME#N` for a ticket in another repo (pin bumps cite the factory ticket); a bare number means the PR's own repo.
- `--sym <function name>` gives a useful map; a topic word or a not-yet-existing symbol gives an empty map. For new code, say so in the brief.
- Pr-body lines are strict: `Fixes-PR: #N` or `Fixes-PR: none` alone on its line (reason on the next line); `Done: <exact item text> Checked: <run>`; `Skipped: <exact item text> Reason: <why>`. The match uses the item's first words, so paste the item text, not "items 1 and 2". Run `features/acceptance-checklist/pr_acceptance.py <body> --repo <r> --title <t>` locally before `gh pr edit`.
- The live skill copies (template AND `scripts/`) drift from the repo after merges. The merge queue syncs both after each software-factory merge, with a backup first. A stale `fill_briefs.py` fails with KeyError on new template fields.
- Run one merge queue per repo at a time; parallel queues push each other out of date.
- Run `fill_briefs.py` (and anything that calls triage) with cwd = the repo or PR clone: it reads `.github/review-rules.toml` by relative path. Map repo name to local dir where they differ (khmoiz/job-hunter lives in `linkedin-scraper-to-listing`).
- Repos with their own role scheme (job-hunter triage returns reviewer profiles such as reviewer-sonnet, reviewer-fable): review by profile one-shot run with cwd = the PR worktree, never the main checkout (tests there run old code). Put the full brief inside the worktree; reviewer profiles can not read outside the repo.
- Agent shells export a PYTHONPATH from another Python version, which breaks binary imports (PIL) in 3.11 tools and old pre-push runners: run `git push`, merge scripts and repo tests with `env -u PYTHONPATH`. After a factory release that fixes the runner, re-install each repo's pre-push stub (`baseline/hooks/install.py`), because the stub keeps running the runner of the release it was installed from.
- A private repo whose CI job "was not started" (payments / spending limit) is an owner billing action, not a code fault: report it and do not retry.
- A worker's summary of CI state is a claim: read the status description and the job log yourself.
- Pre-empt a block a reviewer raised on the last PR of the same kind before dispatching review: for pin bumps, add a `Checked:` line that `.github/local-checks.toml` factory_ref was set by `pin_drift.py --bump` (with the `pin_drift.py .` result) to every bump PR body. The bump that had it passed round 1 in all repos; the one without it took a second alignment round.

## Repo completeness
- software-factory must show every profile, skill, plugin, hook, script and cron job in use: `features/inventory/inventory.py` gives each live item a state (repo, manifest, drift, missing) by kind-specific location (never by bare name match, which hides missing items). Job-hunter-only items go to the manifest with their home repo; third-party ones with their source; guard hooks are owner-only exports.
- Classify a live skill's origin from its SKILL.md frontmatter (`author`, `license`, LICENSE file, vendor URLs): `Nous Research`, `community` or a named outside author is third-party; `Hermes Agent` or no metadata with owner-specific content is the owner's. Show the owner the list before copying; scrub home paths first.
- For a drifted skill, never sync by mtime: produce a per-skill diff report (repo-only / live-only line counts, last repo commit, live mtime) and let the owner pick per skill. Sync direction differs per item (repo-to-live after a merged repo change, live-to-repo for owner edits), so state the direction per item.
