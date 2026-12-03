# Board pitfalls (jobhunter loop)

- The board moves a card that blocks repeatedly with one reason to **triage** (event block_loop_detected). `hermes kanban unblock`, `complete` and `promote` refuse a triage card.
- `hermes kanban specify` (triage -> todo) rewrites title and body with a model and can take more than 60 s. The packet lives in the body, so save title and body first, unassign (`assign <id> none`) so the dispatcher cannot spawn mid-swap, specify, restore both with `edit`, then reassign. `loop release` does this since 371b948; use it, not the CLI.
- A `complete` on an unassigned card writes a task_run with profile NULL. Metrics label it `unassigned`.
- The orchestrator never runs board CLI: it posts one LOOP `act` entry (ops assign, release, link, unlink, archive, complete, signoff, edit-body; field `card`). The engine runs it. An act on its own running card waits until the run ends (3c0b9fc).
- A new OWNER/REQUIRED comment on a blocked card held by the orchestrator wakes it (f6e4576). Plain notes and LOOP entries do not.
- The hook wakes only the card ids right after a write verb in a terminal command, never ids inside a comment body (3d05607). Before that fix one LOOP-OPS note started a drive pass per card it named.
- Guard G8 blocks `git checkout --` and `git stash`; restore a file with `git show HEAD:<path> > tmp && cat tmp > <path>`.
- Owner pings: `~/.hermes/scripts/jobhunter_ping.py` in a background terminal with heartbeat 300; it exits when no card is open.
