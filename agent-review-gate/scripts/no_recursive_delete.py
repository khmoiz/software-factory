#!/usr/bin/env python3
"""pre_tool_call hook for worker and reviewer agents: block recursive deletes, point to `trash`.

Install: copy to ~/.hermes/agent-hooks/no_recursive_delete.py, chmod +x, run --selftest. The profile
configs in profiles/<p>/config.yaml wire it to terminal|execute_code (fail_closed). Exit 2 stops the call.
"""

import json
import re
import shlex
import sys

MSG = (
    "Blocked by owner rule: no recursive delete (rm -r, rm -rf, rm -fr, rm --recursive, find -delete on dirs). "
    "Use `trash <path>` instead; it moves the item to the Trash and can be restored."
)

# shortcut: a regex for code payloads; a delete inside a called script is not seen
CODE = re.compile(r"shutil\.rmtree\b")
SEPARATORS = {";", "&&", "||", "|", "&", "(", ")", "`"}


def _recursive_rm(tokens):
    for i, tok in enumerate(tokens):
        if tok.rsplit("/", 1)[-1] != "rm":
            continue
        for flag in tokens[i + 1 :]:
            if not flag.startswith("-"):
                break
            if flag == "--recursive" or (not flag.startswith("--") and "r" in flag.lower()):
                return True
    return False


def _find_delete_dirs(tokens):
    return "find" in tokens and "-delete" in tokens and "-type" in tokens and "d" in tokens


def recursive_delete(command):
    """True when a shell command text contains a recursive delete."""
    for line in command.splitlines():
        try:
            lexer = shlex.shlex(line, posix=True, punctuation_chars=True)
            lexer.whitespace_split = True
            tokens = list(lexer)
        except ValueError:
            tokens = line.split()
        # split on command separators so each command is checked on its own
        segment = []
        for tok in tokens + [";"]:
            if tok in SEPARATORS or set(tok) <= set(";&|()`") and tok:
                if _recursive_rm(segment) or _find_delete_dirs(segment):
                    return True
                segment = []
            else:
                segment.append(tok)
    return False


def blocked(payload):
    args = payload.get("tool_input") or {}
    if CODE.search(str(args.get("code") or "")):
        return True
    return recursive_delete(str(args.get("command") or ""))


def selftest():
    bad = [
        "rm -rf build",
        "rm -fr build",
        "rm -r build",
        "rm -R build",
        "rm --recursive build",
        "cd x && rm -rf y",
        "ls | xargs rm -r",
        "find . -type d -name cache -delete",
        "sudo rm -rf /tmp/x",
    ]
    good = [
        "rm file.txt",
        "rm -f file.txt",
        "trash dir",
        "echo 'rm -rf build'",
        'echo "rm -rf build"',
        "grep -rn rm src",
        "find . -name '*.pyc' -delete",
        "git status",
        "cat rmlist.txt",
    ]
    for c in bad:
        assert recursive_delete(c), c
    for c in good:
        assert not recursive_delete(c), c
    assert blocked({"tool_input": {"code": "import shutil; shutil.rmtree('x')"}})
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
