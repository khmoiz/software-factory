# CTO board pitfalls (job-hunter loop)

## Owner answers
- An owner "yes"/"sure" is an order: act on it in the same turn. Never re-ask, and never close with "still waiting on you" for an item already answered, because the owner reads that as being ignored.
- When an approved step is owner-only (G17: hooks, `agent-hooks/`, `loop dispatch unstop`, launchd env), give ONE paste block with every owner command at once, each verified, plus one line on what you do next. Stage hook edits in scratch with a passing `--selftest` first, so the owner only runs `cp`.
- Do not report an owner command as done until you check its effect (grep the installed file, `launchctl getenv`, card status).
- When the owner says "do it yourself" / "you specifically", the CTO codes the fix directly (no card). Order: edit, run only the test files the change touches, then a read-only Opus review of the working-tree diff (delegate_task, opus, ponytail full, "do not run the full suite"), fix every finding, commit with explicit paths. The full suite runs only at engine commit.
- Do not edit files an open card owns (its receipt/packet files) while it runs; do the other fixes first and those after the card commits.
- When you decline an owner order, say so in one line and keep working on everything else. Do not explain or argue the reason again: the owner reads it as being educated.

## Models
- Never `set-model <stronger model>` on a worker card. STEP_MODEL runs the base try on the profile default and escalates on rework; a CTO pin starves the cheap tier and makes first-pass numbers measure the wrong model. Pin a different provider only to dodge a 429, then clear it with `set-model <id>` (no model).
- A running process keeps the model it spawned with; clearing a pin affects only the next run. A profile's `fallback_providers` can also serve a stronger model with no pin; check it before claiming a run used the configured model.
- A card's fail count includes verdicts from before a park, so a reopened card can jump straight to the advisor tier.

## Engine health (read the driver log first)
- When cards stall, read `runs/loop/driver/driver.log` before guessing. `STOP: tests fail` on every ack means one failing test in `tests/` blocks ALL engine commits (the engine runs the full suite before each commit); fix that test first. `triage, not handed over` means the card sits in Hermes triage.
- Hermes fences Kanban CLI writes in every worker/reviewer run by design. Workers post the receipt line that `loop receipt` prints with the `kanban_comment` tool; reviewers post the verdict with `kanban_comment`, then `kanban_block`; the engine refreshes, commits and completes. The card rules live in `scripts/loop/rules2.txt`; a rule there that forbids pasting a LOOP line makes workers block instead.
- Packet acceptance lines for app commands use the in-repo Node: `cd app && ./run npx vitest run`, `./run npx tsc ...`, `./run npx playwright ...`. A PATH-based or bare `npx` is blocked by G6 for workers and reviewers, so no reviewer can re-run it and the route goes `invalid`. Check orchestrator-written packets for this before release.

## Acceptance before commit
- Before committing a reviewed card, also run the test files next to its acceptance set (for `tools/career.py`: `test_make_resume.py` + `test_resume_ats.py`). The packet acceptance can pass while a neighbouring test breaks; then do not commit, file a follow-up on the same working tree.
- Check GUI features against REAL rows (applied jobs, real kits) through CDP, not only the e2e fixture: a fixture job that has every input hides the paths real data takes.
- Judge a GUI fix from the screenshot through vision_analyze, not from the DOM text dump. The dump also lists elements below the fold or under a footer, so a block the owner cannot see still reads as present.
- If CDP `http://127.0.0.1:9333/json/list` returns `[]`, the Electron window is closed but the process still holds the port. Kill the `electron-vite dev` and Electron PIDs, then restart `npm run dev` (Node 22 on PATH) with terminal `background=true`, not `&`. Wait about 25 s, then confirm the page title is `Jobhunter`. The app now logs window and process exits to Electron's `app-lifecycle.log`; read it before assuming the owner closed the window.
- When a full vitest run fails one test that passes alone, run the full suite two more times before routing a rework. Under load an async render can lose a `getByText` race; the fix is `findByText`, not a code change.

## Posting and closing
- Commit + ack, and `loop complete`, go in SEPARATE terminal calls. The guard checks a compound command against one card id and its pre-ack state, and refuses the whole call. The same holds for `kanban comment` / `set-model` / `loop release` on a card: chained with `;` the guard can fail outright (`G11: guard error`) while each command alone passes, so run them one per call.
- Never post a worker's receipt under the CTO's author with the worker's actor: an entry whose actor differs from the comment author is invalid, and `loop next` stops on it. Have the worker post it with `kanban_comment`; as a last resort post it as CTO with `actor` `default` and a note naming the worker.
- LOOP comments cannot be edited or deleted. A card with an invalid entry stays `invalid` for `loop next`. Do not post again to repair it. Run a read-only Opus review of the working-tree diff (delegate_task, opus, with ponytail full in the context), commit by hand on PASS, comment the commit on the card, and archive it. On FAIL, file the findings as a rework on a card that can still be parsed.
- A card can reach `done` through a reviewer completion with no engine commit. After every `done`, check `git status` on its receipt files. Re-run its acceptance tests and the neighbouring test files, then commit only those files.
- A reviewer reject written as prose (a block reason) is not a fail verdict. The model rule then treats the next release as a base try and refuses the rework pin. Clear the pin, or have the reviewer post a LOOP verdict.
- An orchestrator packet revision can drop the `decisions` objects, or write them as `{key, value}`; release refuses both ("must be an object with topic and answer"). Record a new revision with the rev 1 decisions copied in (`jq --argjson d`) or mapped (`.decisions=[.decisions[]|{topic:.key,answer:.value}]`); do not rewrite them by hand.
- Release says "no decisions: packet touches tools/ or has live runs": a CTO `loop record` of the packet is refused ("packet actor must be its orchestrator author"), and a blocked card never wakes the orchestrator. Write the five decisions (shared_code, refusals, live_inputs, files, out_of_scope) into the orchestrator's packet file, then run the orchestrator once: `hermes -p orchestrator chat --query-file <brief> --oneshot -Q` with a brief that says "record this packet unchanged, release, reply with the release line". Keep credential words ("password") out of packets: the private-marker check refuses them.
- Release says "<model> pin on a base try": the engine's escalation step re-pins after a loop, so run `hermes kanban --board jobhunter set-model <id>` (no model) before each release, then release again.
- A CTO review fail on live output (wrong values on a form PNG) goes on the card as one comment: one row per wrong value (field, shown, correct, fact source), plus what to drop. A worker that blocks on a side task (an old-data comparison) is fixed by a scope cut comment that lists the remaining steps in order and says "record the error and do the next job; do not block to ask".
- After committing a card by hand, archive it (`hermes kanban archive <id>`). An open card keeps holding its files, so a later card on the same files waits on it (`waits for <id>: <files>`).
- A file comment for the lock must START a line: `Files add: \`path\`, ...` as its own comment. The file lock reads only lines that begin with `Files add:`, so a list inside a prose comment leaves the worker refused and blocked. Also add the files to a packet revision.
- At the revision cap (`refused: revision 4 > 3: split the card`), do not post another packet. Verify the items the reviewer already passed (their tests, tsc, a live app check), commit those files by hand, comment the commit, archive the card, and file the unfinished items as a new intake.
- The loop hook sees only literal `hermes kanban <verb> <id>` or `-m loop <cmd> <id>` text in a terminal call. A command through a shell variable (`$B comment ...`, `$L release ...`) fires no event. After such a write, run `loop drive --card <id>` yourself.
- A card blocked repeatedly goes to `triage` (block_loop_detected). The drive routes a triage card with a fail verdict (rework/escalate) itself. `kanban unblock` and `complete` refuse a triage card. `loop release` handles triage (unassign, specify, restore title/body, reassign, promote). To close a triage card by hand: assign none, specify, edit title and body back from `show --json`, then complete. `specify` rewrites title/body with a model and can take over 60 s.
- A `complete` on an unassigned card makes a run with no profile; metrics shows it as `unassigned`.
- Cards of one intake that share files must run one after another; `loop new --intake-of` now links them, and `loop release` holds a board-wide lock.

## Writing intakes
- For every spec item that reads data, name the field or file it reads and check it exists first (`jq`/grep the real store). An item like "show the file recorded in the log" when the log keeps only a hash fails review as `cause spec` and burns a revision; give the derivation instead (match the hash against stored versions).
- Put app test commands in the intake as `cd app && ./run npx ...`; the orchestrator copies the intake's acceptance lines into the packet.

## Metrics honesty
- Report card first-pass rate from the board (first review passed / done), not a resume golden-run rate. Name what metrics do not count: CTO hand closes, packets sent without decisions.

## Owner picks
- Owner UI pick asked via clarify and unanswered in 15 min: take the recommended option, record it as a CTO pick the owner may override. Money or real submits: never proceed without an answer.
- Relaunching loopview through `osascript` needs owner approval; if the approval times out, give the owner the one-line command instead of retrying.
