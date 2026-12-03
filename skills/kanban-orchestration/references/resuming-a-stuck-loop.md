# Resuming a stuck loop ("continue where we left off")

1. List only open cards: `hermes kanban --board <b> list | grep -v -E '\bdone\b|archived'`. The `kanban_list` tool sorts by priority and truncates at 100, so done cards hide the open ones.
2. `show <id>`: read `Latest summary` and the last comments, then the worker log `~/.hermes/kanban/boards/<b>/logs/<id>.log` and `~/.hermes/logs/gateway.error.log`. Runs that exit 1 in about 1 s with "Kanban execution unknown; retained by owner" usually mean the model tier is rate-limited (look for "rate-limited for <model>" in the error log), not a loop bug.
3. Release held cards with `python3 -m loop release <id>`; guard G3 blocks `hermes kanban unblock`. A release run from a script or `execute_code` does not pass through the post_tool_call hook, so no event fires: run `python3 -m loop drive --card <id>` yourself (repo venv python, PYTHONPATH unset). Drive also redraws status.html via `status_tiles.render()`.
4. When the top tier (Opus) is rate-limited, do not retry or edit the escalation ladder: route to gpt-6.1-sol or gpt-6.1-terra, or ask the owner. A worker's receipt may already exist from an earlier rc=0 run; only the verdict is then missing.
5. Do not restart the gateway from a session it hosts; it ends that session.
