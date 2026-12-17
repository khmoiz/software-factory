"""The base (AST) index check. run_checks.py (the refresh runner) and agent-review-gate/scripts/preflight.py both call it.

It lives next to run_checks.py: the installer pins a whole factory checkout, so the runner finds it beside itself,
and preflight.py finds it through the repo layout. No install step is needed.
"""

import datetime
import os
import subprocess


def base_index_age_ok(target, head_time):
    """(ok, note). Reads `base ast list`: the row for this repo path must be synced at or after HEAD's commit time.
    ok is None when the index cannot be read or has no row for this repo."""
    try:
        r = subprocess.run(
            ["base", "ast", "list"], cwd=target, capture_output=True, text=True, timeout=600, stdin=subprocess.DEVNULL
        )
    except (OSError, subprocess.TimeoutExpired):
        return None, "base ast list failed"
    if r.returncode != 0:
        return None, "base ast list failed"
    real = os.path.realpath(target)
    for ln in r.stdout.splitlines():
        cells = [c.strip() for c in ln.split("|")]
        if len(cells) < 5 or not cells[3].startswith(real):
            continue
        try:
            synced = datetime.datetime.fromisoformat(cells[4])
        except ValueError:
            return None, "unreadable sync time"
        fresh = synced.timestamp() >= head_time
        return fresh, "index synced" if fresh else "index older than HEAD"
    return None, "no base index for this repo"
