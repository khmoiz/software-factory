# Hermes Kanban pitfalls (verified 2026-11-16, jobhunter board)

- `~/.hermes/agent-hooks/file_lock.py` reads only BACKTICKED paths on lines that START with `Your files only:` or `Files add:`. Plain paths, or the list on the same line as `Goal:`, give an empty list and the lock checks nothing. Verify with `file_lock.card_files(db, task)` after creating a card.
- Python plugins of all profiles share one host process: `os.environ` labels (e.g. `setdefault("LOOP_PROFILE_LABEL")`) are NOT per profile; the first loaded wins. Resolve actor from task_runs (metadata.worker_session_id -> profile), or pass the profile as a CLI arg in the per-profile shell-hook config.
- Hermes auto-promotes and starts a child when its parents finish, bypassing any manual release/resource check.
- `kanban block` fails on a card in review ("cannot block"); `reassign` of a review card keeps it in review, so reassigning to the executor would make it review its own work.
- `kanban unblock` of a card that already had a review run returns it to review with the reviewer, not to the executor; reassign to the executor when a rework is needed.
- Codex-plan quota wall: run outcome `rate_limited`, event `respawn_guarded rate_limit_cooldown`, no failure counted. Read the window with `hermes -p <profile> usage --provider openai-codex`. The cooldown can outlast the window reset.
- Profile fallbacks change the served model (worker-haiku -> sonnet, worker-luna -> haiku); judge reviewer tiers by served model (hook on_session_end record), not profile.
- Reviewers sometimes post `ack` or their own receipt; only the orchestrator may post ack/escalate/hold/release.
- Never run `jobhunter_status_page.py` directly (stale handler launches oneshot sessions); use a stubbed safe render.
- After a rate-limited run the quota text stays in `tasks.last_failure_error`; once a later run ends normally the respawn guard reads it as `blocker_auth` and parks the card forever. `reassign` clears it only when the profile changes; `block` then `unblock` clears it (now via `loop release`, since the guard blocks raw unblock).
- A card auto-escalated to `triage` has no CLI exit except `specify` (LLM rewrite). `hermes_cli.kanban_db.specify_triage_task(conn, id, author=...)` with no title/body moves it to todo unchanged.
- New shell hooks show `not allowlisted` in `hermes hooks doctor` and do not fire. Record consent per profile with `agent.shell_hooks.record_consent_from_config(load_config(), accept_hooks=True)` under that profile's HERMES_HOME.
- Hermes refuses board writes from a delegated worker; the orchestrator runs board-writing demos itself.
- Regex guards over shell text also match words inside quoted comment text; post long comment text with `--body-file`.
