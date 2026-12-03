#!/usr/bin/env python3
"""pre_tool_call hook: parallel kanban cards never edit the same file.

Install: copy to ~/.hermes/agent-hooks/file_lock.py, chmod +x, and in each worker/reviewer profile config.yaml:
  hooks:
    pre_tool_call:
      - matcher: write_file|patch
        command: ~/.hermes/agent-hooks/file_lock.py
        timeout: 10
        fail_closed: true
Add {"event": "pre_tool_call", "command": "<same path>"} to <profile>/shell-hooks-allowlist.json (gateway runs
are non-interactive and skip an unallowlisted hook with only a log warning). Test: `file_lock.py --selftest`.

A card's files are the backticked paths on its "Your files only:" line (body) and on any comment line that
starts with "Files add:". A trailing "/" means a folder; globs work. For a write_file/patch call from a kanban
worker (HERMES_KANBAN_TASK): the path must be in the worker's own list, and if another RUNNING card on the same
board lists that path and started earlier, it holds the lock. Calls without HERMES_KANBAN_TASK are not checked.
shortcut: shell writes (terminal, execute_code) are not seen; the reviewer's git diff check covers them.
"""

import fnmatch
import json
import os
import re
import sqlite3
import sys

BOARDS = os.path.expanduser("~/.hermes/kanban/boards")
FREE = (".trash/", "career/scratch/", "graphify-out/", ".base/")  # scratch areas any card may write (per project)
TICK = re.compile(r"`([^`\s]+)`")


def declared(text):
    out = []
    for line in (text or "").splitlines():
        s = line.strip().lstrip("-* ").strip()
        if s.lower().startswith(("your files only", "files add:")):
            out += [p for p in TICK.findall(s) if "/" in p or "." in p]
    return out


def covers(pattern, rel):
    if pattern.endswith("/"):
        return rel.startswith(pattern)
    return rel == pattern or fnmatch.fnmatch(rel, pattern)


def card_files(db, task_id):
    body = db.execute("select coalesce(body,'') from tasks where id=?", (task_id,)).fetchone()
    text = (
        (body[0] if body else "")
        + "\n"
        + "\n".join(r[0] for r in db.execute("select coalesce(body,'') from task_comments where task_id=?", (task_id,)))
    )
    return declared(text)


def find_board(task_id):
    for b in sorted(os.listdir(BOARDS)) if os.path.isdir(BOARDS) else []:
        p = os.path.join(BOARDS, b, "kanban.db")
        if os.path.exists(p):
            db = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
            row = db.execute("select workspace_path, started_at from tasks where id=?", (task_id,)).fetchone()
            if row:
                return db, row
    return None, None


def check(payload, task_id, db, row):
    path = (payload.get("tool_input") or {}).get("path")
    root, started = row
    if not path or not root:
        return None
    full = os.path.realpath(os.path.join(root, os.path.expanduser(path)))
    root = os.path.realpath(root)
    if not full.startswith(root + os.sep):
        return None
    rel = os.path.relpath(full, root)
    if rel.startswith(FREE) or "/.trash/" in rel:
        return None
    own = card_files(db, task_id)
    if own and not any(covers(p, rel) for p in own):
        return (
            f"File lock: `{rel}` is not in this card's 'Your files only' list. Do not edit it. "
            "If the card needs it, stop and use kanban_block with the reason; the orchestrator adds it."
        )
    for other, ostart, title in db.execute(
        "select id, coalesce(started_at,0), title from tasks where status='running' and id!=?", (task_id,)
    ):
        if ostart <= (started or 0) and any(covers(p, rel) for p in card_files(db, other)):
            return (
                f"File lock: `{rel}` is held by running card {other} ({title[:60]}). Work on your other files, "
                "or stop and use kanban_block(kind='dependency') with the reason; you resume when it is done."
            )
    return None


def selftest():
    import tempfile

    d = tempfile.mkdtemp()
    db = sqlite3.connect(os.path.join(d, "k.db"))
    db.execute("create table tasks(id, title, body, status, started_at, workspace_path)")
    db.execute("create table task_comments(task_id, body)")
    db.executemany(
        "insert into tasks values(?,?,?,?,?,?)",
        [
            ("A", "card A", "- Your files only: `tools/x.py`, `tests/test_x.py`, `.venv-b/`", "running", 10, d),
            ("B", "card B", "- Your files only: `tools/x.py`, `tools/y.py`", "running", 20, d),
            ("C", "card C", "no list", "running", 30, d),
        ],
    )
    db.execute("insert into task_comments values('B', 'Files add: `tests/test_y.py`')")

    def p(f):
        return {"tool_input": {"path": f}}

    assert check(p("tools/x.py"), "A", db, (d, 10)) is None
    assert "held by running card A" in check(p("tools/x.py"), "B", db, (d, 20))
    assert check(p("tools/y.py"), "B", db, (d, 20)) is None
    assert check(p("tests/test_y.py"), "B", db, (d, 20)) is None
    assert "not in this card" in check(p("tools/z.py"), "A", db, (d, 10))
    assert check(p(".venv-b/lib/a.py"), "A", db, (d, 10)) is None
    assert check(p("career/scratch/a.png"), "A", db, (d, 10)) is None
    assert "held by running card A" in check(p("tools/x.py"), "C", db, (d, 30))
    assert check(p("/etc/hosts"), "A", db, (d, 10)) is None
    print("selftest ok")


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        selftest()
        sys.exit(0)
    task = os.environ.get("HERMES_KANBAN_TASK")
    if not task:
        sys.exit(0)
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        sys.exit(0)
    db, row = find_board(task)
    msg = check(payload, task, db, row) if db else None
    if msg:
        print(json.dumps({"action": "block", "message": msg}))
        sys.exit(2)
