#!/usr/bin/env python3
"""Usage guard for a Kanban board (no LLM). Run by a no_agent cron every 10 minutes.

Copy to ~/.hermes/scripts/<board>_usage_guard.py and set the constants.
Create the job with cronjob_manage: action=create, schedule='every 10m',
no_agent=true, script='<board>_usage_guard.py'.

It logs the provider's account windows. When the session or the week is nearly
used, it parks the READY cards that match TITLE_LIKE (status 'scheduled'), so no
worker starts and fails halfway. After the reset it returns them. It prints a
line only when it changes something (empty stdout sends nothing).

Limits: a running card is not stopped; cards of another session on the same
account are not parked unless TITLE_LIKE matches them.
"""

import datetime
import json
import os
import sqlite3
import subprocess

HOME = os.path.expanduser("~")
BOARD = "myboard"  # board slug
PROVIDER = "anthropic"  # provider with a usage endpoint
TITLE_LIKE = "%"  # SQL LIKE on the card title, e.g. 'P2-%'
ASSIGNEES = ("worker-haiku", "reviewer-sonnet")
LOG = f"{HOME}/.hermes/logs/{BOARD}_usage.log"  # or a git-ignored path in the repo
PARK_SESSION, PARK_WEEK, RESUME_SESSION = 88, 92, 50  # percent used

DB = f"{HOME}/.hermes/kanban/boards/{BOARD}/kanban.db"
STATE = f"{HOME}/.hermes/scripts/.{BOARD}_usage_guard.json"
KANBAN = ["hermes", "kanban", "--board", BOARD]


def main():
    r = subprocess.run(
        ["hermes", "usage", "--provider", PROVIDER, "--json"], capture_output=True, text=True, timeout=60
    )
    try:
        windows = {w["label"]: w for w in json.loads(r.stdout[r.stdout.find("{") :])["windows"]}
        session = float(windows["Current session"]["used_percent"])
        week = float(windows["Current week"]["used_percent"])
    except Exception:
        return  # no reading: change nothing
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    with open(LOG, "a") as f:
        f.write(f"{now} session_used={session:.0f} week_used={week:.0f}\n")
    try:
        parked = json.load(open(STATE))["parked"]
    except Exception:
        parked = []
    if session >= PARK_SESSION or week >= PARK_WEEK:
        db = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
        marks = ",".join("?" * len(ASSIGNEES))
        ids = [
            row[0]
            for row in db.execute(
                f"select id from tasks where title like ? and status='ready' and assignee in ({marks})",
                (TITLE_LIKE, *ASSIGNEES),
            )
        ]
        if ids:
            reason = f"usage guard: session {session:.0f}% used, week {week:.0f}% used; returns after the reset"
            subprocess.run(
                KANBAN + ["schedule", ids[0], reason] + (["--ids"] + ids[1:] if ids[1:] else []),
                capture_output=True,
                text=True,
                timeout=60,
            )
            json.dump({"parked": sorted(set(parked + ids))}, open(STATE, "w"))
            print(
                f"[usage guard {now}] session {session:.0f}% used, week {week:.0f}% used. "
                f"Parked {len(ids)} ready card(s): {' '.join(ids)}"
            )
    elif parked and session < RESUME_SESSION and week < PARK_WEEK:
        subprocess.run(KANBAN + ["unblock"] + parked, capture_output=True, text=True, timeout=60)
        json.dump({"parked": []}, open(STATE, "w"))
        print(f"[usage guard {now}] session {session:.0f}% used after the reset. Returned {len(parked)} card(s).")


if __name__ == "__main__":
    main()
