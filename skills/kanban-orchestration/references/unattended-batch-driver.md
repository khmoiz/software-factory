# Unattended batch driver (finishing the tail of a card batch)

Use when several cards are in flight and the owner wants progress without spending orchestrator turns on polling. One background script does the routine gating, and the orchestrator is woken only when a decision is needed.

## Shape

1. **Finisher** (`finish.py <ids>`), run once per cycle. For each card:
   - route `refresh`: run the refresh, then re-route.
   - route `done` with board status not done: complete it.
   - route `ack`:
     1. Check that the newest pass verdict's snapshot still matches its files.
     2. Run that card's test files and the private check on its tracked files.
     3. Commit only those paths (`git add -- <paths>`, then `git commit -- <paths>`).
     4. Record the ack, clear triage if needed, then complete.
   - Any other route: print it and move on.
   - On any failed check, print `STOP: <reason>` with the last 300 chars of **stdout+stderr**. Never index `splitlines()[-1]`: an import error leaves stdout empty, and the finisher then crashes instead of reporting the failure.
2. **Driver loop** (`driver.sh`, background, `notify=true`). Every 3 minutes it:
   - runs the finisher
   - re-routes stalled cards (see below)
   - releases the next cards through the release command
   - redraws the status page
   - at milestones, posts close entries and releases the final review
3. **Exit conditions:**
   - the goal card is done
   - `STOP` or `Traceback` appears in **this cycle's** output: write each cycle to its own file and grep that file, because grepping the log tail re-triggers on an earlier, fixed failure
   - no state change for 60 minutes: a reviewer run often takes over 40

## Pitfalls

- **Run the repo venv with `PYTHONPATH` unset** (`unset PYTHONPATH` at the top of the driver, an env without it in `subprocess`). An inherited agent `PYTHONPATH` shadows venv packages, so tests fail with an ImportError that comes from the environment, not the code.
- **Keep the agent's `PYTHONPATH` for Hermes's own interpreter.** Save it first (`HPP=$PYTHONPATH; unset PYTHONPATH`) and pass `PYTHONPATH=$HPP` only to the calls that import `hermes_cli` (for example `specify_triage_task`). Hermes's interpreter finds its own packages through that variable, so a global unset breaks every triage move with a ModuleNotFoundError.
- **A receipt must not list a file that every run rewrites** (a metrics `latest.json`, a cache stamp). The snapshot over it changes on the next run, so the finisher's snapshot check fails forever on correct code. List only the card's source, test and per-card evidence files; put the rule in the receipt template.
- **Post the full receipt template on every worker card before release.** Workers repeatedly post receipts with no file list or no env. The card then routes `invalid` or lands in triage, and the driver cannot move it. The driver also re-sends the template and reassigns any card in triage or routed `no files list`.
- **The release command reads the file list from the card body** (`Your files only:` line), not from comments. Edit the body before release.
- **Check `model_override` on every card before release** (and clear stale ones). A leftover override silently runs the review on a lower-tier model, and the loop refuses the verdict only after the run.
- **Order by shared files, and check link direction.** When two cards touch the same file and one has reviewed but uncommitted work in it, that card must be the parent. Read `task_links` before release. A reversed link lets the second card start editing the first card's file. If that happens, verify the first card's snapshot still matches before going on.
- **A QA card whose real result is a product NO** routes `rework` forever. Accept the QA result in a comment, record the defect as further work, and close it. Do not burn its retries.

## After the final review

Turn the reviewer's "Further work" table into cards with one script: blocked, not released, with an idempotency key per row, priority from the table, and `ponytail` + `asd-ste100` skills. Give them a title prefix different from the build cards (`FW-`), so the build count the owner tracks does not jump, and tell the owner how many cards were made. The script must pass `--workspace dir:<repo>`; before a release, the body needs a `Repo root:` line and backticked paths on a `Your files only:` line at line start. Without them the worker blocks on the guard (no repo path, no file list) and the release refuses the card. **Check each finding against live state before creating its card**; a reviewer can be wrong about installed state (for example, a cron reported missing that is active). Release a subset only on the owner's word, and serialize cards that share a file.
