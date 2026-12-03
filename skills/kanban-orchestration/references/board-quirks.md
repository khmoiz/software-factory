# Board quirks and how to work with them

## Force-load skills on a card
- Set skills at creation: `hermes kanban create ... --skill ponytail --skill asd-ste100`. A worker then has the skill in context without choosing to load it.
- No command edits skills on an existing card. If cards already exist, update the `skills` column (a JSON list) in `~/.hermes/kanban/boards/<board>/kanban.db` for cards that are not running. Copy the database first.
- Force-load only what each card needs. A large skill on every card costs context in every run. Put review skills on QA cards only.

## A card in triage
- A card that blocks three times moves to `triage` (`block_loop_detected`). `complete`, `unblock` and `promote` do not work on it, and every card behind it waits.
- To return it: answer the open points in a comment, set `status='todo'` in the database, then run `hermes kanban --board <board> dispatch`.
- To prevent it: tell the worker in the card body to choose the smallest option that agrees with the specification, record the choice in the handoff, and stop only for a rule conflict or a risk to data. A strict "stop on any open point" rule causes repeated blocks.
- A strict rule added later (for example "no environment drift") can make a running card stop. Name the permitted exceptions in the same comment.

## A review card that never spawns
- The respawn guard reads `last_failure_error` on review cards too. A worker card that hit a quota wall and then handed off keeps that text, so the reviewer is held with `blocker_auth` forever.
- `block` and `unblock` refuse a card in review. Assign it to another profile and back; a profile change sets `consecutive_failures = 0` and `last_failure_error = NULL`.

## Shared working folder
- Workers on a `dir` workspace share one tree and one build folder. Parallel cards collide in builds and tests, and reviewed work mixes with unfinished work, so one commit per task is not possible.
- Link cards into one sequence (`hermes kanban link <parent> <child>`) so one card writes at a time. Commit when no card is running.
- A feature card or an owner card used as a parent stalls the whole chain while it waits for a person. Unlink code cards that can be built with fixture data.

## Handoff file lists
- The `files` list in handoff metadata can be incomplete. After staging by that list, run `git status --short <dir>` and check for untracked files that the committed files import.

## Reading `kanban list` in a script
- A row prints as: status symbol, id, status, assignee, title. The title is field 5, so count one card prefix with `hermes kanban --board <board> list | awk '$5 ~ /^P2-/ {print $3}' | sort | uniq -c`. A filter on the wrong field prints nothing and exits 0. Check that the total matches the card count you expect.

## Workspace of a new card
- The `kanban_create` tool makes a `scratch` workspace when no workspace is given, so a repo card runs in an empty temp folder. Create repo cards with the CLI: `hermes kanban --board <board> create "<title>" --assignee <profile> --workspace dir:<absolute repo path> --skill asd-ste100 --created-by default --body "$(cat body.md)"`. Check `workspace: dir @ <repo>` in `show` before the dispatcher picks the card. No CLI command changes a workspace. For cards not yet started (reclaim and block a running one first), copy `kanban.db`, then `update tasks set workspace_kind='dir', workspace_path='<repo>' where id in (...)`, read it back, and release; otherwise `archive` the card and create it again.

## Hold a card until a time
- `schedule` parks a card but does not release it at a time. Create the card with `--initial-status blocked`, then add a one-off `no_agent` cron job at the release time whose script runs `hermes kanban --board <board> unblock <id>` (`catch_up: true`, so a sleeping Mac still runs it). Chain later cards behind it with `link`; a child unblocked into `todo` waits for its parent.

## Cards for the orchestrator
- Create them with `--initial-status blocked` and assignee `default`, so the dispatcher does not start a worker on them.

## Ledger primitives for tooling built on the board
Check these with `--help` and one scratch board before code depends on them; they decide what a loop or adapter must add itself.
- `hermes kanban --board <b> show --json <id>` returns `task`, `comments` (`author`, `body`, `created_at`), `events`, `runs`. The task has no version field, so there is no compare-and-swap on a card; the only atomic transition is `claim --ttl`. One orchestrator session at a time.
- `comment --author <name>` is free text: any shell can post as any profile. Detect actor/author mismatch in the data, but do not treat the author as proof of identity.
- No command edits or deletes a comment, so prefixed JSON comments (`LOOP {...}`) work as an append-only state log on the card itself. Read back after every write (the exact text must appear in `show --json`) before treating it as acknowledged; check `--max-len` trimming of long bodies.
- Dispatched workers and reviewers (delegate fence) cannot mutate the board through the `hermes kanban` CLI; only their Kanban tools work, and those record the true author. Board probes and board writes a card needs (create a scratch board, post as another author) are orchestrator steps: run them yourself, record that as an exception on the card, and give the worker the evidence file. Reviewers can still call `kanban_create`: write "do not create cards; ask the orchestrator" in every reviewer section, and archive and record any card a reviewer creates.
- A child created `--initial-status blocked` stays blocked when its parent completes; release it with `unblock` after the resource check.
- `create` takes `--json`, `--idempotency-key`, `--initial-status blocked`, `--max-retries N` (N=3 means initial plus two retries), `--max-runtime`, `--skill`, `--workspace dir:<path>`, `--created-by`. Confirm the id key in the `--json` output before an adapter parses it.

## Reviewing how a board was used
Mine `show --json` per card rather than titles. Look for: `unblocked` events with no owner comment before them (automation lifting a pause), `completed` with no review run (self-completion), `model_override` different from the assignee's model (lost executor identity), comments that add scope after the first `claimed` event, `rate_limited`/`respawn_guarded`/`crashed` chains, and `blocked` events with `kind: null`. Turn each pattern into a rule the next design enforces, with one test per rule.

## One ledger board, never a copy
- Work goes on the owner's named ledger board (`--board <slug>` on every call). Do not create a second board, a board copy or a separate task list as the source of truth: work on a copy is invisible to the owner's status page and to the other sessions. Keep your own work apart with your own title prefix, your own tracking card and your own goal in the status page's `plain.json`, not with a new board.
- "Make your own version of the kanban" or "launch the kanban board" can mean the owner-facing status page, not a board: ask which file or view before acting, and check the repo handovers and the status-page parts (`references/status-page.md`) first.
- A scratch board is acceptable only for probing CLI behaviour (one archived probe card), never for project work.
- If project work already landed on a copy: reclaim and block its running card with the reason, post a `correction:` comment on its tracking card (not the ledger; kept as read-only history, no delete), create one tracking card on the real board that lists each earlier card with executor, reviewer, models and verdict, recreate only the open cards there with real `--parent` links, and repoint every board default in code, CLI and docs (a fix card with a test that the no-argument default is the ledger slug).
- `boards import` always makes a NEW board, moves `dir` tasks to `triage` and keeps the display name; an export archive holds full comments, so keep it out of git.

## Releasing a gated card set
- Create the whole dependent set `--initial-status blocked` with `--parent` links, so the gateway dispatcher starts nothing. Record the owner's authorization as a comment on the feature card first.
- Release one dependency wave at a time: run the resource check, then `unblock <ids>` only for cards whose parents are done (at most 2 workers plus 1 reviewer).
- Wait without polling from a model turn: a bash waiter script loops `show --json` every 60 s until no listed card is `ready|running|todo|review`, then prints each status and last comment; run it as a background terminal job with notify. Include `review` in the busy states, or the waiter fires at handoff before QA.
- Give workers and reviewers the exact record format in the card body (one JSON template per record kind: receipt with `files` and top-level `env`, verdict with `result` and `not_run`, refresh with boolean `ok` and a list of bare 64-hex hashes). Without it, workers post receipts with no file list or env (the router answers `invalid`, a reviewer rejects correct code, and the card stalls in triage), and reviewers invent shapes (a hash map, a `sha256:` prefix, no `result`). Post the template before release, not after the first failure.
- **Clear stale `model_override` before a card's review.** A card paused and resumed keeps an old `set-model` value, so its review runs on that model (same tier as the executor) and the router refuses the verdict only after the paid run. Check `select model_override from tasks` for every card of a wave and clear it with `set-model <id>` (no model).
- **Order a dependency by who already holds the shared file.** When a card's reviewed but uncommitted work sits in a file another card will edit, that card is the parent; a reversed link lets the second worker start on top of unsigned work. Before releasing, compare the `link` direction with `git status` of the shared files, and recompute the first card's snapshot if the second one ran at all.
- **A QA card whose correct result is a product NO routes `rework` forever.** The loop treats the fail verdict as a rejected try. When two runs give the same NO, close the card with the QA result in a comment, record it as an exception in the closing pack, and put the product defect on the further-work list, rather than spending the last try.
- **The board does not wait for the loop's gate.** A reviewer can `kanban_complete` a card whose state entries the routing tool rejects (it skipped one of the executor's commands, or posted no verdict at all). Every reviewer section says: re-run each receipt command exactly as written (a broader command that covers it does not count), post your own verdict and refresh, run the routing command on the card, and complete only when it returns the sign-off step; otherwise fix the records first.
- On the notification, check the evidence yourself before the next wave: re-run the cards' test files, run the named `graphify explain` queries, confirm the receipt and verdict actors and models differ by tier, and `git status --short` shows only the planned files. Then post the `ack` entry (commit sha, or `not committed: <reason>`) and release the next wave.
- **A fix that a card needs is that card's parent, never its child.** Linking the fix behind the card it unblocks (to protect shared output files) makes a deadlock the reviewer can only report; block the waiting card instead, run the fix first, then release the card. After any `link`, read both cards' `parents` and `children`.
- **`unblock` returns a card to the status it was blocked from.** A card a reviewer blocked from `review` goes back to `review` under the same reviewer, so the executor never reworks it. To send it back for rework: `reassign <id> <executor>` then `reopen-review <id> --reason ...`, and confirm `ready <executor>` in `show`.
- **`reopen-review` works only on a card in `review`; a `done` card cannot be reopened.** When a done card's records are in an old or wrong format but a later card re-tested its change on the final snapshot, do not create a card just to repost records: post a `correction:` comment naming it a legacy record and the later evidence (card, snapshot, test count), and undo any reassignment you made while trying. A re-review that adds no new evidence only spends a run.
- **Workers append notes after the JSON in a state comment.** Parse prefixed JSON comments with `json.JSONDecoder().raw_decode` (first object, trailing text ignored), and make the read path report a malformed comment as `invalid` with exit 1, never a traceback: one bad append-only comment otherwise stops routing for the whole card.
- **A full-suite run on a dirty shared tree exits non-zero from other cards' failures.** Record it in a separate `baseline` field of the receipt (command, raw exit, every failed test id, artifact, ts), not in `checks`, so the router does not count it as a failed check; the reviewer checks that no failed id belongs to the card's own tests.
- **Reviewers of a card cannot read another board.** When history lives elsewhere (an old board, earlier cards), export it once to a file in the repo's ignored run folder (per card: id, runs, executor tries, reviews with model and result, exceptions) and point the reviewer at the file.

## Finishing a card set unattended (driver)
When the owner steps away or limits your turns, replace per-card turns with one background driver, so each orchestrator turn handles every card at once:
- A finisher script takes card ids; per card it reads the router (`loop next`), runs `refresh` when routed there, completes cards routed `done`, and for `ack`: recompute the verdict snapshot, run the listed test files, run the private check on the tracked files, commit only those paths, record the ack, move a triage card back, `loop complete`. It prints one line per card and `STOP: <reason>` with the real error text (stdout plus stderr), never an index into empty output.
- A bash driver loops every 3 minutes: finisher, route rework and stalled receipts (triage, or `invalid: no files list`) back to the executor with the receipt template, `loop release` for open cards in order, redraw the status page. When the loop cards are done it runs the closing pack once; when the pack and the proof cards are done it posts the tracking cards' close entries and releases the final review.
- It exits on the final card done, a STOP in the current cycle (write each cycle to its own file and grep that, or an old STOP in the log ends every restart), or about an hour with no status change. Run it as a background job with notify and no polling turns; restart it after each fix.
- Unset `PYTHONPATH` at the top of the driver and in the finisher's subprocess env.

## Showing the owner that a loop works
When the owner asks for proof or accountability, run one script (in the repo's ignored run folder) with two parts and save its output beside it. Part 1 reads the real ledger read-only and prints, per state comment: time, kind, posting profile, served model, short snapshot, result, then the tool's routing decision. Part 2 creates cards on the scratch board, posts each entry under its actor's name with read-back, prints the routing decision after every post, and archives the card: a normal path to done, a same-tier review, a sign-off without the refresh, an owner hold that outlasts a later pass, three failed tries, and a forged actor. Then explain the log columns and entry kinds in one table each; owners new to the format ask.

## Usage guard
- A no-agent cron script can read `hermes usage --provider anthropic --json` and park ready cards with `hermes kanban schedule <id> <reason>` near the limit, then return them with `hermes kanban unblock` after the reset.
