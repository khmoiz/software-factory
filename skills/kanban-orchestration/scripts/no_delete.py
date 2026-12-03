#!/usr/bin/env python3
"""pre_tool_call shell hook: agents never delete; they move files to .trash/ in the same folder.
Install: copy to ~/.hermes/agent-hooks/no_delete.py, chmod +x, run --selftest, then per profile:
  hermes -p <p> config set hooks '{"pre_tool_call": [{"matcher": "terminal|execute_code", "command": "<abs path>", "timeout": 10, "fail_closed": true}]}'
and add {"event": "pre_tool_call", "command": "<abs path>"} to the "approvals" list in
~/.hermes/profiles/<p>/shell-hooks-allowlist.json (gateway workers never answer the consent prompt).
Exit 2 with a block message stops the tool call."""

import json
import re
import sys

# shortcut: a regex on the command text, a delete inside a called script is not seen; the reviewer check covers that
DELETE = re.compile(
    r"(^|[;&|(`$]|(?<!git)\s)(rm|rmdir|unlink|srm|shred)(\s|$)"
    r"|\bfind\b[^\n]*\s-delete\b|\bfind\b[^\n]*-exec\s+rm\b"
    r"|\bgit\s+clean\b|\bgit\s+rm\b(?![^\n;&|]*--cached)"
    r"|\bshutil\.rmtree\b|\bos\.(remove|unlink|rmdir|removedirs)\b|\.unlink\(|\.rmdir\("
    r"|\bfs\.(rm|rmSync|unlink|unlinkSync|rmdir|rmdirSync)\b|\bxargs\b[^\n]*\brm\b"
)

MSG = (
    "Blocked by owner rule: no deletes. Move the file to a .trash folder in the same directory: "
    "mkdir -p <dir>/.trash && mv <file> <dir>/.trash/  (if the name exists there, add .<YYYYmmdd-HHMMSS> "
    "before the extension). `git rm --cached` is allowed only where the card names it."
)


def blocked(payload):
    args = payload.get("tool_input") or {}
    text = "\n".join(str(args.get(k) or "") for k in ("command", "code", "script"))
    return bool(DELETE.search(text))


def selftest():
    bad = [
        "rm -f a.txt",
        "cd x && rm -rf y",
        "rmdir d",
        "find . -name '*.pyc' -delete",
        "git clean -fd",
        "git rm tests/x.py",
        "python3 -c 'import os; os.remove(\"a\")'",
        "shutil.rmtree(p)",
        "Path(p).unlink()",
        "ls | xargs rm",
        "unlink f",
    ]
    good = [
        "mkdir -p d/.trash && mv d/a.txt d/.trash/",
        "git rm --cached profile.json",
        "grep -rn remove src",
        "npm run format",
        "echo confirm",
        "git status",
        "cat rmlist.txt",
    ]
    for c in bad:
        assert blocked({"tool_input": {"command": c}}), c
    for c in good:
        assert not blocked({"tool_input": {"command": c}}), c
    print("selftest ok")


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        selftest()
        sys.exit(0)
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        sys.exit(0)
    if blocked(payload):
        print(json.dumps({"action": "block", "message": MSG}))
        sys.exit(2)
