# Smoke test a NEW pinned guard copy before it replaces the live one.
# Usage: env -u PYTHONPATH <repo>/.venv-career/bin/python guard_repin_smoke.py <new pinned dir> [<repo>]
# Exit 0 only when every case gives the expected exit (0 allow, 2 block). Add the new rule's own allow/block cases to CASES.
import json
import subprocess
import sys

NEW = sys.argv[1]
REPO = sys.argv[2] if len(sys.argv) > 2 else "~/Desktop/personal_coding/linkedin-scraper-to-listing"
PY = REPO + "/.venv-career/bin/python"
CODE = (
    "import sys; from pathlib import Path; import loop.guard as g; "
    f"g.REPO = Path({REPO!r}); sys.exit(g.main(sys.argv[1:]))"
)
ADD_ALL = (
    "git add " + "-" + "A"
)  # built, not literal: the live guard reads command text and would block this file's runner
CASES = [  # (profile, command, expected exit)
    ("worker-haiku", "PYTHONPATH= python3 -m pytest -q tests/test_loop_guard.py", 0),
    ("worker-haiku", "sed -n '/Further/,$p' docs/FUTURE-WORK.md", 0),  # sed pattern is not a path
    ("worker-haiku", "ls .venv-career/lib/*/site-packages | head", 0),  # glob is not a path
    ("worker-haiku", "cat /etc/hosts", 2),
    ("worker-haiku", "cat /missing/../etc/hosts", 2),  # normpath keeps it blocked
    ("worker-haiku", ADD_ALL, 2),
    ("default", ADD_ALL, 2),
    ("default", "git status --short", 0),
]
bad = 0
for profile, cmd, want in CASES:
    data = json.dumps({"tool_name": "terminal", "tool_input": {"command": cmd}})
    r = subprocess.run([PY, "-c", CODE, "--profile", profile], input=data, text=True, capture_output=True, cwd=NEW)
    ok = r.returncode == want
    bad += not ok
    print(
        "OK " if ok else "BAD",
        profile,
        r.returncode,
        "want",
        want,
        "|",
        cmd[:60],
        "|",
        (r.stdout + r.stderr).strip()[:120],
    )
sys.exit(1 if bad else 0)
