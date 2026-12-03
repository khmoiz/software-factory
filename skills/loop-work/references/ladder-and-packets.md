# Ledger entries, ladder and rework routing (jobhunter loop)

## Ladder (owner order, overrides complete-plan.md §8.2)
base (1+2) -> higher tier (1+2) -> top tier Opus (1+2) -> advisor Fable (diagnose, back through plan, one advised try at top tier) -> owner. Ceiling 10 executor attempts.
Why: Fable before the cheap retries and fallbacks fail wastes the scarcest budget.

## Packet (before release)
`python3 -m loop record <id> packet.json`: kind packet, actor default, revision, goal, `files` LIST, `acceptance` LIST of commands. `loop release` refuses a card without a valid packet (`no_packet`) and `loop record` rejects non-list fields, so a `no_packet` engine line means: post the packet.
Write each acceptance command exactly as a reviewer will type it, and tell the reviewer in the card to run them verbatim: the route matches command STRINGS, so a superset (`pytest tests/test_loop_*.py` for a packet that names `tests/test_loop_flow.py`) does not count and a PASS verdict is marked invalid ("QA did not run packet acceptance"). Fail verdicts are exempt (route fix `9bdcd26`).
Pre-post packets for queued cards while they wait; a card body change gets a packet revision with a `note`.

## Verdicts
A verdict is a `LOOP {json}` comment by the reviewer (kind verdict, result, cause on fail, snapshot, files, env, checks, not_run). Prose ("Reviewer verdict: FAIL") is not an entry. After every reviewer turn run `python3 -m loop next <id>` and `python3 -m loop paths <id>`; `invalid` or `qa` after a verdict means the entry is missing or malformed. Send it back to the same reviewer with a pointer to one of its earlier valid verdicts; never write it yourself.
Since `9bdcd26` a second fail verdict on the same receipt adds no try (one try per receipt). G14 gap: a reviewer that claims a card from review makes it `running`, and a G14 that checks only status `review` never fires, so a reviewer can block with a prose-only verdict; until the guard covers every open status, check `loop next` after every reviewer block.
A verdict on a receipt whose own checks failed is invalid ("QA on a receipt with a failed check"): the worker asked for review too early. Keep the reviewer's findings, and route the card back to the worker with both the failed check and the findings (steps below); the guard should refuse `kanban_request_review` while the newest receipt has a check with exit != 0.

## Routing a failed card back to the executor
1. Route must say `rework` (`loop next <id>`).
2. If the card is in triage: `specify_triage_task(conn, '<id>', assignee='worker-haiku', author='default')` via Hermes python (`~/.hermes/hermes-agent`, `hermes_cli.kanban_db`). The card lands in review under the worker and the dispatcher picks it up; `loop release` then fails with "not blocked", which is harmless.
3. If blocked with the reviewer and the route says `rework`: `python3 -m loop release <id>` (reassigns to the executor of the newest receipt). If the route says `invalid` (no countable verdict), `loop release` will not reassign: use `specify_triage_task` when in triage, or `hermes kanban assign <id> worker-haiku` then `loop release <id>` when blocked.
4. Comment the concrete rework items (from the verdict) on the card, then log on LOOP-OPS.

## Parallel cards on one working tree
All worker cards edit the same checkout, so a full-suite check (`tests/test_loop_*.py`) on one card sees the other cards' unfinished edits and fails for causes the card cannot fix (reviewers then fail it with cause orchestrator). When cards run in parallel, each packet's acceptance names only that card's own test files; the orchestrator runs the full loop suite once after the last of them lands, before the re-review. A test that breaks because of another card's change is fixed by the card that owns the test file: route it there, never widen the first card's files onto a running card's file.

## Stale vs waiting
Since `68f8aee` a card blocked only by open parents routes `wait (parents open)`, not `stale`. A `stale` line now means blocked over an hour with no open parents and no wait entry: look at it.
