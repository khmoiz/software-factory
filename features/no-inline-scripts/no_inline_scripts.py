#!/usr/bin/env python3
"""pre_tool_call hook for worker and reviewer agents: block inline python code and heredocs.

Blocks `python -c`, `python3 -c` (any python[version] with -c, flags before it allowed) and any `<<` heredoc.
The message points to a script file under ~/.hermes/cache/scratch. Install: see README.md. Exit 2 stops the call.
"""

import json
import re
import sys

MSG = (
    "Blocked by owner rule: no inline scripts (python -c, python3 -c, heredoc <<). "
    "Write the script to ~/.hermes/cache/scratch/<name>.py and run the file: python3 ~/.hermes/cache/scratch/<name>.py."
)

# shortcut: the regex sees only the command text, so a python -c inside a called script is not seen; upgrade if it bites
INLINE_PY = re.compile(r"(?:^|[\s;&|(])python[\d.]*\s+(?:-\S+\s+)*-c")


def blocked(payload):
    args = payload.get("tool_input")
    if not isinstance(args, dict):
        args = {}
    command = str(args.get("command") or "")
    return bool(INLINE_PY.search(command)) or "<<" in command


if __name__ == "__main__":
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        payload = None
    # fail closed: a payload that does not parse is blocked
    if not isinstance(payload, dict) or blocked(payload):
        print(json.dumps({"action": "block", "message": MSG}))
        sys.exit(2)
