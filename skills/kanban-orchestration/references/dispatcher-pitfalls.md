# Dispatcher pitfalls

## Review card never spawns: `respawn_guarded {'reason': 'blocker_auth'}` every minute
Cause: the card keeps `last_failure_error` (quota/429 text) from the implementer's earlier rate-limited runs. After `review_requested`, `check_respawn_guard` (hermes_cli/kanban_db_dispatch.py) matches that text and parks the review lane forever, even though the reviewer's credentials are fine. Gateway log shows "kanban dispatcher stuck ... blocker_auth".
Fix: reassign away and back — `hermes kanban --board <b> assign <id> orchestrator` then `assign <id> <reviewer>`. A profile change clears `last_failure_error` and `consecutive_failures`. `block`/`unblock` does not work on a card in review ("cannot block").

## Orchestrator gate on a reviewer block
A reviewer may block (needs_input) only because an acceptance item is impossible (e.g. the source has no data). If the code is approved, commit it, then close the card with `kanban_complete(task_id=...)` and move the open item to the owner question list. A later "blocked" notification for the same card is stale: check `show` status before acting.
