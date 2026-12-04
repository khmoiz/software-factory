#!/usr/bin/env python3
"""pre_tool_call hook for agents: block a GitHub post whose body fails ste-lint or holds a local path.

Checks `gh issue|pr create|comment|edit` and `gh release create|edit`. The body comes from
--body-file / -F / --notes-file (a file, `-` is stdin and passes) or --body / -b / --notes (text).
Every other command passes at once. Exit 2 with a block JSON stops the call.
Install: see "GitHub post lint hook" in agent-review-gate/README.md. Run --selftest after install.
"""

import importlib.util
import json
import re
import shlex
import sys
from pathlib import Path

STE_LINT = Path(__file__).resolve().parents[2] / "baseline/hooks/ste-lint.py"
LOCAL_PATH = re.compile(r"/(?:Users|home)/[^/\s]+/")
SUBS = {("issue", "create"), ("issue", "comment"), ("issue", "edit"), ("pr", "create"), ("pr", "comment"),
        ("pr", "edit"), ("release", "create"), ("release", "edit")}  # fmt: skip
FILE_FLAGS = {"--body-file", "-F", "--notes-file"}
TEXT_FLAGS = {"--body", "-b", "--notes"}
MAX_LINES = 8
_ste = None


def _lint(text, name):
    global _ste
    if _ste is None:
        # the file name has a hyphen, so load it by path; loaded only for gh posts
        spec = importlib.util.spec_from_file_location("ste_lint", STE_LINT)
        _ste = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_ste)
    findings, _ = _ste.lint(text, filename=name)
    out = [f"{f['file']}:{f['line']} {f['rule']}" for f in findings if f["level"] == "advisory-free"]
    for n, line in enumerate(text.splitlines(), 1):
        if LOCAL_PATH.search(line):
            out.append(f"{name}:{n} local-path")
    return out


def _bodies(seg):
    """(name, text) for each body in one gh segment."""
    for j, tok in enumerate(seg):
        flag, eq, val = tok.partition("=") if tok.startswith("--") else (tok, "", "")
        if not eq:
            if j + 1 >= len(seg):
                continue
            val = seg[j + 1]
        if flag in FILE_FLAGS and val != "-":
            try:
                yield val, Path(val).read_text(encoding="utf-8")
            except OSError:
                pass  # missing file: gh fails on its own
        elif flag in TEXT_FLAGS:
            yield "<body>", val


def findings(command):
    if "gh" not in command:
        return []
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|")
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:
        return ["<command>:0 parse-error"]  # fail closed
    out, seg = [], []
    for tok in tokens + [";"]:
        if tok and set(tok) <= set(";&|"):
            gh = [i for i, t in enumerate(seg) if t.rsplit("/", 1)[-1] == "gh"]
            if gh and tuple(seg[gh[0] + 1 : gh[0] + 3]) in SUBS:
                for name, text in _bodies(seg[gh[0] + 3 :]):
                    out += _lint(text, name)
            seg = []
        else:
            seg.append(tok)
    return out


def message(found):
    return "\n".join(found[:MAX_LINES] + ["Fix the text, then post again."])


def check(payload):
    """Block message, or None to allow."""
    if not isinstance(payload, dict):
        return "Hook payload is not JSON. " + message([])
    args = payload.get("tool_input")
    found = findings(str((args if isinstance(args, dict) else {}).get("command") or ""))
    return message(found) if found else None


def selftest():
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        bad, good = Path(d, "bad.md"), Path(d, "good.md")
        bad.write_text("Line one.\nThe tool is seamless.\n")
        good.write_text("The tool runs in 2 s.\n")
        assert findings(f"gh issue create -t x --body-file {bad}") == [f"{bad}:2 marketing-adjective"]
        assert findings(f"gh release create v1 --notes-file={bad}")
        assert findings("gh pr comment 1 --body 'see /Users/me/x'") == ["<body>:1 local-path"]
        assert findings(f"cd x && gh pr create -F {good}") == []
        assert findings(f"gh pr create -F {Path(d, 'missing.md')}") == []
        assert findings("gh issue comment 1 -F -") == []
        assert findings("echo 'is seamless' | gh issue list") == []
    assert check(None)
    print("selftest ok")


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        selftest()
        sys.exit(0)
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        payload = None
    msg = check(payload)
    if msg:
        print(json.dumps({"action": "block", "message": msg}))
        sys.exit(2)
