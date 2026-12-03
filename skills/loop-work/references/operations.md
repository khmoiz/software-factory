# Loop operations: close, commit, re-pin, push, QA cards

Run the loop venv as `env -u PYTHONPATH .venv-career/bin/python -m loop ...`. Run Hermes's own python (`~/.hermes/tools/python-3.14.9+*/bin/python3`, for `kanban_db.specify_triage_task`) WITH the Hermes PYTHONPATH: without it `hermes_yaml` fails on `ruamel`.

## Write and release a work packet

The packet writer owns completeness; no reviewer or dissenter layer is a substitute for these mechanical checks.

1. Keep the card body in a file (`runs/loop/card-<name>.md`) and create the card from it; restore from it whenever a tool rewrites the body. Write or patch the spec file in one call, see it succeed, and only THEN run `hermes kanban edit --body "$(cat ...)"` in a later call: in one parallel batch a refused write (stale-read guard) leaves the old text on disk and the card silently gets the old spec. Grep the board body for a new phrase after each edit.
2. For every function the card changes, grep its callers in `tools/` AND `tests/` (`grep -rn "<symbol>" tools/ tests/`). Every file that calls, imports or patches it goes on the packet `files` list AND the body's `Your files only:` line (the file lock reads the body, not the packet). A missed caller in `tools/` or a test that fakes the old shape costs a whole extra worker run. Engine auto-scope adds the import closure to the body line, and the owner's edit lock treats every body-listed file as held, even though `loop release` does not: a running card whose closure pulled in a common module (`tools/career.py`) locks it for every other worker. Before releasing a card that edits a widely imported module, grep the running cards' body lines for it and queue behind the holder rather than let the worker start and stop. Auto-scope follows imports only: a new app command (IPC) also needs `app/src/main/index.ts` (allowlist), `app/src/main/bridge.ts`, `app/src/preload/index.ts`, `app/src/renderer/src/env.d.ts` and `app/tests/bridge.test.ts`, which no import reaches, plus any fixture the e2e needs; list them all in revision 1 (each missed one is a stop plus a handback).
3. Acceptance: the card's own test files only, cheapest first; a live run (golden subset, renders) once and last, on the fewest postings that prove the change. Never `pytest tests/` (the full suite runs once per group).
4. Before a live baseline, read the code it runs: a golden/QA command can still call an old path after the shipped path changed, and then its PASS proves nothing.
5. After `loop release`, read the assignee: the engine can reassign a card to the orchestrator or escalate it to the advisor/top tier. Reassign to the cheapest profile that fits (`hermes kanban assign <id> worker-haiku`; a run card with no code also goes to a worker). A ready umbrella card assigned to the orchestrator spawns a no-op Opus run: `block` it with the reason until its check is due.
6. To pause a card, use `loop dispatch stop <id>`: a `hold` entry does not stop the dispatcher from claiming it again.
7. Check the packet file before `loop record`: `loop packet-check <packet.json>` (a FILE path, not a card id). It refuses a packet without the `decisions` list (shared_code, refusals, live_inputs, files, out_of_scope) and any private marker, including a `career/` path in the goal text and words like "password" in a decision answer; describe such a path or say "secret" instead. Orchestrator-written packets often lack decisions, and a refused release after the parent closes strands the card: nothing hands it back. When a parent closes, `loop release <child> --dry-run` each child; for a refusal, write the next revision yourself (keep the orchestrator's goal, add decisions, `absorbs` any newer OWNER/REQUIRED/PARKED comment id) and release.
8. The file guard reads the BODY's `Your files only:` line, not the packet, and an orchestrator act `edit-body` can write a stale body (approved Files-add lines vanish while it reports ok). After any packet revision that adds files, run `bash <skill>/scripts/sync_files_line.sh <id>` (rebuilds the line from the newest packet) and grep the board body.
9. A tool outside the repo that a card must run (e.g. the Node version an app pins, `/opt/homebrew/opt/node@22/bin/`) goes on a body line `Read only outside the repo: \`<dir>/\``; acceptance then sets `PATH=<dir>:$PATH`. Check the pinned version (`.nvmrc`, `engines`) against `which -a node` first: the first node on PATH is often the wrong one.

## Close a card by hand (the engine stalled or refused)

0. Batching (owner 2026-11-24): group related cards (same feature or shared file). Workers and reviewers run only the card's own tests; the full suite runs ONCE per group after its last card passes, then the live baseline (golden) once; never `pytest tests/` in a work card's acceptance. One review per group unless the feature has one card; a small round-2 fix goes to reviewer-sonnet. When a pass verdict leaves `loop next` at "refresh" (only the orchestrator may post it and nothing wakes it), the CTO closes the card with steps 2-5 below: commit, `loop refresh`, ack with the full 64-hex verdict snapshot, override if the CTO posted the receipt, `hermes kanban complete`. Untriage with no model rewrite: `~/.hermes/tools/python-3.14.9+*/bin/python3 <skill>/scripts/untriage.py <id>`. Owner review snapshots go outside the repo: `~/hermes-outputs/job-hunter-snapshots/<date>-<card>/` with a README of results and known defects (`<skill>/scripts/snapshot_golden.sh <dest> <golden output>`).

1. `loop next <id>` must say `ack` or `done`. A triage card: `specify_triage_task(connect(board='jobhunter'), id, author='default')` first. Never the CLI `hermes kanban specify`: it rewrites the title and body with a model and drops the `Your files only:` line (release then says "no file list"); if it ran, restore both from the body file under `runs/loop/` with `hermes kanban edit`.
2. Commit only the card's tracked files: `git commit -m ... -- <files>`. Take the files from the UNION of every receipt on the card (`jq` each `kind: receipt` entry's `files`), not the newest receipt: a rework receipt lists only that round's files, so earlier rounds' edits stay uncommitted. Add new untracked files with `git add <path>` first.
3. Run `loop refresh <id>` BEFORE the ack. Then record the ack in its own command with the 64-hex snapshot of the pass verdict written out (check it is non-empty before `loop record`: a failed shell lookup yields an empty snapshot, and that invalid ack makes refresh print "acked" and refuse): `echo '{"kind":"ack","snapshot":"<hex>","commit":"<sha>"}' > f.json; loop record <id> f.json`.
4. Then, in a SEPARATE command, `loop complete <id>`. The guard checks the whole command line before any part runs, so `record ...; complete ...` in one call is refused because the card is not acked yet.
5. Route stuck though the reviewer passed (a reviewer posted a receipt-shaped entry, so the newest receipt looks unreviewed; or an invalid ack blocks refresh): verify the change yourself, record `{"kind":"override","actor":"default","reason":"<why, what you checked>"}`, `specify_triage_task` if in triage, then `hermes kanban --board jobhunter complete <id> --result "<commit; override reason>"` in the next command. The audit lists every override. Two refusals that always need this override: `G2: the executor of this card may not complete it` (you posted the receipt, so the gate counts you as executor), and `G2: complete is blocked until the loop acks this card (route: plan, no packet yet)` on an orchestrator-made prep card with no packet. Write the override JSON with write_file, not in the same shell call as the `complete`: the guard refuses the whole command, so the file written earlier in it never exists.

## Commit a patch alone (file holds another session's edits)

`git commit -- <path>` commits the working-tree file (with the other edits) and an unpathed `git commit` is blocked by G8, so commit the patch through the index:
```bash
[ -z "$(git diff --cached --name-only)" ] || exit 1          # index must be empty
git apply --cached runs/loop/<id>/fix.patch
C=$(git commit-tree $(git write-tree) -p HEAD -m "<msg>" -m "Card <id>, reviewer pass. Committed from the patch only.")
git update-ref refs/heads/main $C HEAD
git apply --check runs/loop/<id>/fix.patch && git apply runs/loop/<id>/fix.patch   # working tree too, when it applies
```

## Find what broke a test (regression)

- Bisect over every commit in a clean copy (`git archive <sha> | tar -x`, plus the git-ignored files the suite reads), not only commits that touch the failing file: a fixture or `conftest.py` commit changes behaviour without touching the code under test.
- Judge a fix in a clean copy with and without the patch and diff the FAILED lists: failures present in both are the copy's missing files, not the fix.
- Receipts run only the card's own tests, so a card can ship a regression elsewhere; run the full suite in a clean copy before a push.
- `loop gate` reports many failures at a clean HEAD that also fail at the base (dozens, in fact-bank, render or tailor tests): read its first line before anything else. "Not copied (absent): <file>" means `PRIVATE_INPUTS` in `loop/gate.py` names a path that does not exist (e.g. `career/profile.json` while the file is at the repo root), so the clean copy lacks the private input. Fix the path list on the card. Never accept the failures as a baseline.

## Commit exceptions

- A card file that also holds another session's uncommitted edits, or a line the private check flags that already exists in HEAD: commit only the clean files, ack with that commit, post the exception on the card, add a backlog row. Never sweep another session's hunks into a loop commit.
- "Snapshot changed since the verdict": first check whether the receipt listed a file every run rewrites (`runs/loop/metrics/latest*.json`). If so, re-run the card's tests and metrics at the current files, commit, and record the exception; the code did not change.
- Check the private checker on the exact files, never on a folder (it skips folders and passes).
- A card's commit must carry every file its new code calls into, not only its card list: check each new call/keyword argument against HEAD of the callee (`git show HEAD:<callee> | grep <name>`). Tests pass in a working tree that still holds another card's uncommitted change, so a qualified commit can be broken at HEAD and fail the moment that change is parked.

## Product QA cards (golden runs)

`career.py golden --only` matches full posting stems (`04_remote_us_no_canada`), not short ids; a short id silently selects nothing. The golden command exits 1 on a product NO. In the receipt put it under `not_run` with reason "product QA: result in runs/loop/<id>/verdict.md"; the receipt checks are the code tests only. The reviewer posts a `qa_result` entry, so a NO routes `ack`, not endless rework.

A golden PASS covers only its hard gates. Before reporting it, check the rendered output itself: `<skill>/scripts/skills_orphans.py <pdf dir>` on every PDF (skills line orphans pass the layout gate), the upload file names (`Moiz_Khan_<role title>.pdf`, no location or junk from the posting title), and `vision_analyze` on at least 2 page-1 PNGs. Defects found go to one fix card linked before the apply card, and into the snapshot README.

## Diagnose a product generation failure before changing the model

1. Check which model actually served each step (telemetry rows, `served models per step` in the verdict) and whether a test cap lowered it; production and golden runs can differ.
2. If the gate still fails on the stronger model, the tier is not the lever. Compare, bullet by bullet: the literal prompt, the facts cited, the draft, and why the code check reverted it. Classify the causes (invented content, unsupported posting keyword, checker too strict, contradicting prompt rules, missing instruction) and count them.
3. Check that the prompt input and the checker source agree: a field the writer is shown but the checker does not read (e.g. a fact's `context`) makes true details revert. Fix the largest class: teach the prompt with worked GOOD/BAD examples plus how it is checked, or widen/narrow the checker by an owner rule; run the checker on hand-written sample output before any paid re-run. A renderer failure ("PDF missing") is a code bug; no model fixes it.
4. Send this analysis to a Fable review card; private text stays in git-ignored `runs/`, committed docs use fact ids and placeholders.

## Design rounds with Fable (UI cards)

Owner picks: the owner is the final judge of a design. Show the candidate variants as images (same frozen data snapshot, one named choice apart) as `MEDIA:<path>` lines and ask the pick in that same reply ("reply A, B or A+chart"), recommended option first (often a combination of both variants); the clarify tool shows no images. When the owner prefers an older variant, plan the rework as a combination (favourite + latest winner + what is built) before new mocks. No answer in about 15 minutes on a reversible choice: record "CTO pick, owner may override before BUILD ends" on the design card, move the pick plus shared defects (PNG evidence at 3 sizes) into a REQUIRED comment on the build card, close the design card. Watch a released design card's id so "ROUND N ready" wakes you.

Research first: a redesign starts from research, not restyling. A research card reads the owner's reference links and their nested pages (for loopview: ratatui.rs showcase, examples and widget docs, third-party widget crates, real ratatui apps such as gitui, bottom, oha, kdash, trippy; clig.dev) and writes `runs/loop/<design card>/research/tui-research.md` (sources, widget catalogue with code sketches, real-app screenshots, a pipeline-view proposal, crates with licence and last release); then `reviewer-fable` reviews it against the current mocks; only then a round mocks variants. Both are cards via an intake. A research pass with unverified items, no screenshots or uncompiled sketches is a draft: require a scratch crate that builds, opened screenshots and sources. A round that only changes colours is a failed round; use the widgets the references offer (Braille Chart, grouped BarChart, Canvas, Sparkline, LineGauge, scrollable Table, popups).

1. One `reviewer-fable` design card (skill `impeccable`, pinned model) that writes mocks as `<pre>` HTML under `runs/loop/<id>/mock-vN-{A,B}{-80,,-200}.html`, posts "ROUND N ready" and blocks; a background watcher on that comment wakes you. A separate worker card fixes the data bugs the mock exposed; the build card waits on both.
2. Render each mock with the `.venv-career` Playwright (viewports ~760x520, 1180x820, 1800x1000, full_page) to PNG.
3. One `vision_analyze` per PNG: answer the task list from the screenshot only, then a strict 0-10 UI score and the 3 biggest problems. Tabulate tasks / UI per variant and size; the winner carries forward.
4. Post the table plus every problem named by more than one tester as numbered fixes; `specify_triage_task` if needed, then `loop release` again (returns it to ready). Cap rounds (owner budget); the last round writes the build spec from the winner even below target and names what would pass.
5. Vision UI scores plateau around 6-7 and drift about ±0.5 on the same image, because each tester finds the next-smaller nit. Gate the build card on: all tasks correct at every size, no size below the winning mock's score, nothing clipped or overlapping, every spec fix visible; report the score against the target. An absolute threshold as the only gate can rework forever.

## Protected instruction files

Workers cannot write `AGENTS.md`-style instruction files (the approval prompt times out and the worker rightly stops). When a card's only open item is such an edit, make it yourself, comment on the card that the file is now part of its change, `specify_triage_task` to the reviewer and `loop release` it so the reviewer checks it with the receipt. Keep these files out of worker `Your files only` lists.

## Release says "wait (resource check exit 1)"

`~/.hermes/scripts/jobhunter_resources.py` holds spawns on two gates: free memory (10 %, mirrored in `loop/policy.py` `RESOURCE_MEM_FREE_MIN`) and load average (`wait: load N >= 20`; Playwright Chromium renders inside test runs and the Hermes app itself push it). Run it to see which gate. The engine is event driven: a refused release is NOT retried until the next event on that card, so the card idles. Start one background one-shot that waits for the gate and then releases (`for i in $(seq 1 60); do python3 ~/.hermes/scripts/jobhunter_resources.py >/dev/null && break; sleep 30; done; loop release <id>; set-model ...`), never a loop inside `loop/`.

## Replace a card the CLI cannot move

A reviewer's fail verdict leaves the card in `review`; block + `loop release` returns it to `review`, and the review dispatch then re-assigns reviewer-opus, which re-reviews unfixed code. FIRST compare the newest `review_requested` event time with the fail verdict time: a newer `review_requested` means the worker already fixed it and the running review is the real re-review (only check its model); reopening then wastes a worker run. Move it back to its implementer with Hermes's own transition: (reclaim a running review first) `~/.hermes/tools/python-3.14.9+*/bin/python3 <skill>/scripts/reopen_review.py <id>` (`kanban_db.reopen_review_task`: review -> ready, implementer restored), then `set-model`. Only if that also refuses: do not edit the board database. Create a replacement with the old body plus the orchestrator's addition comments (`t_OLD` -> `t_NEW` in paths), move each child link (`link NEW kid`, `unlink OLD kid`), comment "Replaced by <new>" on the old card and `archive` it, append the new id to `runs/loop/live/cards.jsonl`, then `loop release` it.

## Usage limit wait

Read the 429 text (`worker_result.last_output`): it names the provider and the reset time. Anthropic limited for an hour or more (`rate_limit_cooldown` / `blocker_auth` repeating): move cards to the OpenAI subscription, `hermes kanban --board jobhunter set-model --provider openai-codex <id> gpt-6.1-sol` (before and after `loop release`); reviews go to `reviewer-sol`. Codex limited: route back to Anthropic (`set-model <id> claude-sonnet-5-5` for work, `claude-opus-5-5` for review). `blocker_auth` keeps a card parked on the stored quota error forever; `assign` to a DIFFERENT profile clears it (`last_failure_error` resets per profile). `rate_limit_cooldown` still holds a few minutes after that, then it spawns by itself.

When the owner says to wait for a usage reset: for each running card `reclaim` + `block "Usage wait ... not an owner hold"` (a card in review cannot be blocked; say so), record the ids in a file, set one timer to the reset time. On resume: `hermes auth reset anthropic` if a stored cooldown is still set, then `loop release` each recorded id; kill the timer.

## Status page (`~/.hermes/cache/jobhunter/status.html`)

Renderer `~/.hermes/scripts/jobhunter_status_page.py`; hand-kept inputs in `~/.hermes/cache/jobhunter/plain.json` (`needs_you`, `next`, `goals`, `archived`). Redraw only with `bash ~/.hermes/scripts/status_redraw.sh` (side-effect free); never call `render()` directly (it runs the stale handler, usage fetches and macOS alerts).

1. Back up the script (`.bak-<date>-<topic>`), edit, `python3 -c "import ast;..."`, redraw, then grep the counts out of the HTML AND screenshot the changed section with the `.venv-career` Playwright (`pg.locator('section', has_text='<title>').first.screenshot(...)`); show the image to the owner.
2. Every open card appears in exactly one section (Running, Next, Waiting, Stale, Needs you, Archived). After any rule change, list open cards whose code is in no section; a filter that moves cards out of one list must give them another, or they vanish.
3. Derive lists from the board, never from hand lists alone: hand lists in `plain.json` drift (items for done/archived cards, cards never added to a goal). Filter hand items by live card status; compute totals (phase tiles) from card codes.
4. Archived cards (= not needed) never count in any progress total.
5. A blocked card with an open parent is waiting, not stale; parked orchestrator/owner cards (assignee default) are listed with that reason.
6. Group related tiles under a label (loop/phase tiles together, product goals together); an unlabeled flat grid reads as unrelated.
7. "Clean stale tickets": archive only cards the owner paused or decided not needed (comment the reason first, `hermes kanban --board jobhunter archive <id>`); cards that are live work waiting on parents stay, and the stale rule gets fixed instead. A stale `needs_you` item pops a macOS alert every redraw: remove it from `plain.json` (backup) once every card it names is closed.

## Monitor a running card

- "Running" on the board is not proof of work. On every check, read the run's `worker_pid` (`task_runs`) with `kill -0`, the newest file time under `runs/loop/<id>/`, and the last `worker_result` exit code. A dead pid with status still running, or exit 130 (interrupted: run time limit or sleep), is a stuck card: read what it left (check outputs often show the work finished and only the receipt is missing), post the receipt yourself, and route it on. Do not wait for the next heartbeat.
- Wait with one background watcher per card (`notify`) that loops on the card status and exits on blocked/done/triage/review, then reads the last block reason and the evidence files; never a foreground sleep loop and never several watchers on one card.
- Before re-releasing a card a worker stopped on, answer its question from the data (titles, ledger, the code) in one comment that ends "do not ask again"; a re-release with no answer repeats the same stop.
- Browser apply run cards: worker-haiku quit 5 runs (7 min total) without filling one form; `hermes kanban set-model <id> claude-sonnet-5-5` and scope ONE posting per run (one `progress.md` line each). Generate the resumes as CTO first (`career.py generate <ids> --again --jobs 3`), so the worker only drives the browser.
- `career/applications.jsonl` rows with status `submitted` (an outside-loop run's format) are not seen as applied by `apply_run`, so the queue would apply twice: record each with `tools/apply_log.py mark <job> applied --screenshot <confirmation.png>` after a vision check of the confirmation.
- An intake closes itself when every card it made is done, even when its own acceptance fails. Before reporting an intake done, run its acceptance command yourself (e.g. `apply_run.py status` shows each platform `on`); if it fails, re-file the unmet part as `INTAKE <NAME>-2` with the old body plus why, and release it.
- The more-than-5-reworks rule counts worker runs, not failures: a run card that makes steady progress one item per run trips it and wakes the orchestrator for a no-op each release. When it fires on such a card, put the remaining items in one run instead of re-releasing per item. If the orchestrator answers it with a rebuild (new card, archive this one) while the card holds finished items (e.g. 2 of 3 clean fills), decline: assign the worker, `set-model`, `loop release`; a rebuild throws away the done items and the spec has not changed. Once the card is over its retry limit (the worker reports "over its retry limit"), rebuild it yourself: the orchestrator cannot run `loop new` and the spec file it names may not exist, so write `runs/loop/card-<name>-2.md` with a "State at start (do not redo)" list (code on disk, finished items, stored answers) and only the remaining steps; `loop new --title "<NAME>-2 ..." --files <same files> --spec <that file> --plan skip:frozen-rebuild --intake-of <intake> --goal <slug>`; record the old packet with the new task id and `revision: 1`; archive the old card; assign, `set-model`, `loop release`.
- After every `loop release`, comment or rework, read `status,assignee,model_override`: the engine hands cards to the orchestrator and drops `model_override`; re-assign and `set-model` before the dispatcher claims it. A CTO comment on a blocked card wakes the orchestrator for a hand-back run. Never comment on an owner-parked card: the wake is a wasted run, and while it runs its file list holds, so `loop release` re-links any card sharing a file after it (a parked parent blocks that card for good; `unlink` it once the parked card is idle again). Put resume notes in the handoff file instead.
- Review dispatch keeps the EXECUTOR's override, so reviewer-opus runs on Sonnet (same tier, an invalid review). For every card entering review, read `model_override`; if it is not the reviewer's tier: `set-model <id> claude-opus-5-5` FIRST, then `reclaim <id>`. In the other order the dispatcher re-spawns within a second on the old model. Verify that the newest `spawned` event is later than `model_override_set` (`task_events`). A reviewer that writes its pass as prose (no `LOOP` verdict entry) leaves `loop next` at `qa`: `assign` the reviewer again, `set-model` to the reviewer's tier BEFORE `loop release` (release refuses an override below the reviewer's tier), and ask for the verdict entry only.
- A card can reach `done` with its reviewed diff uncommitted (a reviewer completed it). After any `completed` event, run `git status --short -- <packet files>`; if dirty, commit those files with the card code in the message.
- Orchestrator-made cards: check for duplicate cards (same title, one with an empty body: archive it) and for packet `decisions` written as a map or as a list of plain strings (release refuses both: rewrite as `[{topic, answer}]` in a new revision), and for acceptance commands that call `npx` without the pinned Node PATH.
- Apply fill answers: an `answers.json` `extra` pattern matches only when it equals `apply_kit.pkey(<exact form label>)`; fragments are ignored. Compute keys with pkey from the unfilled required fields in `applications/<id>/fill.json`, and test with `apply_kit._stored`. Derive answers only from owner rules and stored facts. A worker's "no postings left" can just mean their resumes fail the one-page gate: regenerate (`career.py generate <ids> --again --jobs 3`) and dry-run the queue.
- Before any status line about applications ("nothing submitted", counts), read the log: `jq -r 'select(.time|startswith("<date>")) | [.time[11:16],.status,.job_id] | @tsv' career/applications.jsonl` and count `applied` rows; read each row's `reason` (backfilled outside-loop submissions carry the record date, so the app's daily cap counts them as today). Never state submission facts from memory or the summary.
- Keep status reads small: `git status --short -- <card files>` (never bare on `tools/` or `loop/`: their `graphify-out/cache` holds hundreds of untracked files that flood the context).

## Engine (event driven, no cron)

The engine, watch, monitor and status-redraw crons are removed; never re-create them. `loop release`/`record` run the WORKING-TREE `loop/` code (only the guard is pinned), so a loop card's uncommitted change is live on the whole board before its review passes: after a loop card's worker edits, watch the next releases for new behaviour (e.g. file lists that suddenly grow) and post what you see on that card's review. `hermes loop status` prints `engine: event driven; last event <time>` (mtime of `runs/loop/driver/event.log`). The handler also rewrites the metrics file after each `DONE commit` and saves the per-status-change text capture. A line that repeats for a card already done ("route done (acknowledged)") is driver noise, not a stuck card: fix it in the card that owns `loop/drive.py`. Do not run a background driver or sleep-poll watcher.

## Triage cards

Hermes moves a card to triage after repeated blocks (`block_loop_detected`) and refuses `complete` and `unblock` on it ("terminal state"); `loop release` cannot release it either. Move it out first: `specify_triage_task(connect(board='jobhunter'), id, assignee=<next actor>, author='default')` (reviewer when the route says refresh/ack, executor when it says rework), then `loop complete` or let the dispatcher pick it up. A triage card is waiting on the orchestrator, never "queued": check for them on every monitoring pass.

## New agent profile (accountable like every other)

```bash
hermes profile create <name> --clone-from <similar profile> --description "<role>"
H=~/.hermes/agent-hooks; sed 's/--profile <src>/--profile <name>/' $H/loop_guard_<src>.sh > $H/loop_guard_<name>.sh; chmod +x $H/loop_guard_<name>.sh
sed -i '' 's|loop_guard_<src>.sh|loop_guard_<name>.sh|' ~/.hermes/profiles/<name>/config.yaml   # backup first
```
Then: set `skills.auto_load` in its config; copy needed skills into `~/.hermes/profiles/<name>/skills/`; add the new guard script to `~/.hermes/profiles/<name>/shell-hooks-allowlist.json` (copy the source's entries, replace the guard entry, `script_mtime_at_approval` = the script's mtime); check `hermes -p <name> hooks doctor` is healthy and that the guard blocks `git add -A` for the new profile; then a one-shot `hermes -p <name> -z "name your profile and model"`. Log the profile on LOOP-OPS.

## Hermes update

One-shot runs (`hermes -p <p> -z`, used by peer turns and engine wakes) fail while a Hermes source update is unfinished, though gateway-dispatched workers keep running. `hermes update --check` and `--plan` are read-only; `hermes update` restarts the gateway and stops running agents (possibly the chat session). Schedule it with the owner for a moment when no worker runs, and smoke a one-shot afterwards.

## Hermes `loop` plugin install

Install the plugin as a symlink to the repo, never a copy: `ln -s <repo>/hermes-plugins/loop ~/.hermes/plugins/loop` (move any old copy aside first). A copy silently falls behind every plugin commit, so `hermes loop status`/`flow` keep printing old output while the repo tests pass. Check with `hermes -p default loop status` (reads the board, engine line, live health) after any plugin card lands.

## Re-pin the guard (owner step since G17)

The hooks run a pinned copy (`~/.hermes/agent-hooks/loop-guard-pinned`), never the working tree, and it pins ALL of `loop/` (ledger parsing included), not only `guard.py`. So a `loop/ledger.py` fix is not live for the guard until the pin moves either. Symptom that needs one: `G11: guard error: ValueError` / `AttributeError` on every WRITE command that names one card (reads like `loop next` may still pass) = the pinned `loop/` code crashes on that card's entries (prose starting with `LOOP `, a receipt check written as a string, a missing field). G17 refuses every agent a re-pin, so:

1. Fix and commit the cause in `loop/` (with its failing-before test). Before asking the owner, run `loop next <id>` with HEAD and read EVERY malformed entry on the card (and on other open cards), and harden the parser for all of them in one go: one re-pin per malformation shape means repeated owner steps for the same class of fault.
2. Smoke the new copy in scratch first, in its own call (the command text must not name `agent-hooks` or a stopped card): `T=$TMPDIR/pin-check-$(date +%s); mkdir -p $T; git archive HEAD loop | tar -x -C $T; git rev-parse --short HEAD > $T/PINNED_COMMIT; env -u PYTHONPATH .venv-career/bin/python <skill>/scripts/guard_repin_smoke.py $T` (exit 0, every line `OK`).
3. Give the owner ONE command to run in their own Terminal (not Hermes chat): `bash <skill>/scripts/owner_repin.sh`. It archives HEAD's `loop/`, runs the smoke, moves the old pin aside (no deletes, so no approval prompt) and prints old -> new commit. Say in one line why it is theirs (G17, by design) and that the smoke already passed.
4. After "done", re-run the refused command; then `hermes -p <profile> hooks doctor` when a guard rule changed. Log it on LOOP-OPS.

## Push

Only `default` may push (guard G8; force pushes blocked for all). Before `git push origin main`, run the private check over every file in `git diff --name-only origin/main..HEAD` that still exists. Files of running cards stay out until their review passes.

## Fable review cards

Assign `reviewer-fable` and pin `hermes kanban set-model <id> claude-fable-5-2` (a stale `model_override` on a card silently runs the review on a lower model). Give read-only lines for requirement documents outside the repo, ask for a requirement table with PASS/FAIL/NOT CHECKED and the proving command, screenshots under `runs/loop/<id>/shots/`, and an `index.html` the owner can open.
