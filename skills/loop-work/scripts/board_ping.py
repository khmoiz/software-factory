"""Print one line per significant jobhunter board event; exit when no card is open (owner ping).

Run: python3 -u board_ping.py  (background terminal, heartbeat=300). Copy of ~/.hermes/scripts/jobhunter_ping.py.
"""

import os
import sqlite3
import sys
import time

DB = os.path.expanduser("~/.hermes/kanban/boards/jobhunter/kanban.db")
KINDS = (
    "completed",
    "blocked",
    "block_loop_detected",
    "review_requested",
    "changes_requested",
    "archived",
    "created",
    "rate_limited",
    "respawn_guarded",
    "worker_result",
)
OPEN = "status not in ('done','archived')"


def q(sql, args=()):
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    try:
        return c.execute(sql, args).fetchall()
    finally:
        c.close()


last = q("select coalesce(max(id),0) from task_events")[0][0]
while True:
    # shortcut: polls the local DB every 20 s (no model call); upgrade to a kanban event hook if one exists
    rows = q(
        "select e.id, e.task_id, e.kind, substr(coalesce(e.payload,''),1,160), substr(t.title,1,40), t.status "
        f"from task_events e join tasks t on t.id=e.task_id where e.id>? and e.kind in ({','.join('?' * len(KINDS))}) "
        "order by e.id",
        (last, *KINDS),
    )
    for i, task, kind, payload, title, status in rows:
        print(f"{time.strftime('%H:%M')} {task} {title} [{status}] {kind}: {payload}", flush=True)
    last = q("select coalesce(max(id),0) from task_events")[0][0]
    if not q(f"select count(*) from tasks where {OPEN}")[0][0]:
        print(f"{time.strftime('%H:%M')} ALL DONE: no open card on board jobhunter", flush=True)
        sys.exit(0)
    time.sleep(20)
