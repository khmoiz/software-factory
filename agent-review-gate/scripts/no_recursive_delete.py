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

# shortcut: code payloads are regex-matched; a delete in a called script or a computed string is not seen
CODE = re.compile(r"shutil\.rmtree\b")
CODE_EXEC = re.compile(r"os\.system|subprocess|popen", re.I)
QUOTED = re.compile(r"""['"]([^'"]*)['"]""")
LIST = re.compile(r"[\[(]([^\[\]()]*)[\])]")
SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
SEP_CHARS = set(";&|")
MAX_DEPTH = 3


def _name(tok):
    return tok.lstrip("$({`").rstrip(")}`").rsplit("/", 1)[-1]


def _recursive_flag(args):
    for arg in args:
        if arg == "--":
            return False
        if arg == "--recursive" or (arg.startswith("-") and not arg.startswith("--") and "r" in arg.lower()):
            return True
    return False


def _recursive_rm(tokens):
    return any(_name(t) == "rm" and _recursive_flag(tokens[i + 1 :]) for i, t in enumerate(tokens))


def _find_delete_dirs(tokens):
    return "find" in tokens and "-delete" in tokens and "-type" in tokens and "d" in tokens


def _nested(segment, depth):
    # sh -c / bash -c / eval: re-parse the string the shell will run
    for i, tok in enumerate(segment):
        name = _name(tok)
        if name in SHELLS:
            for j, arg in enumerate(segment[i + 1 :], start=i + 1):
                if arg.startswith("-") and not arg.startswith("--") and "c" in arg and j + 1 < len(segment):
                    if recursive_delete(segment[j + 1], depth + 1):
                        return True
                    break
        elif name == "eval" and recursive_delete(" ".join(segment[i + 1 :]), depth + 1):
            return True
    return False


def _check_segment(segment, depth):
    if not segment:
        return False
    # shortcut: any $ or backtick command word followed by a recursive flag is blocked, even if it is not rm
    if segment[0][:1] in ("$", "`") and _recursive_flag(segment[1:]):
        return True
    return _recursive_rm(segment) or _find_delete_dirs(segment) or _nested(segment, depth)


def recursive_delete(command, depth=0):
    """True when a shell command text contains a recursive delete."""
    if depth > MAX_DEPTH:
        return True
    for line in command.splitlines():
        try:
            lexer = shlex.shlex(line, posix=True, punctuation_chars=";&|")
            lexer.whitespace_split = True
            tokens = list(lexer)
        except ValueError:
            tokens = line.split()
        # split on command separators so each command is checked on its own
        segment = []
        for tok in tokens + [";"]:
            if tok and set(tok) <= SEP_CHARS:
                if _check_segment(segment, depth):
                    return True
                segment = []
            else:
                segment.append(tok)
    return False


def blocked(payload):
    args = payload.get("tool_input")
    if not isinstance(args, dict):
        args = {}
    code = str(args.get("code") or "")
    if CODE.search(code):
        return True
    if CODE_EXEC.search(code):
        # string literals are shell text; list-form subprocess args are checked as tokens
        for lit in QUOTED.findall(code):
            if recursive_delete(lit):
                return True
        for inner in LIST.findall(code):
            if _recursive_rm(QUOTED.findall(inner)):
                return True
    return recursive_delete(str(args.get("command") or ""))


BLOCKED = [
    "rm -rf build",
    "rm -fr build",
    "rm -r build",
    "rm -R build",
    "rm --recursive build",
    "cd x && rm -rf y",
    "ls | xargs rm -r",
    "find . -type d -name cache -delete",
    "sudo rm -rf /tmp/x",
    "rm file.txt -r",
    "rm -v -R x",
    "rm -Rf x",
    "sh -c 'rm -rf build'",
    "bash -c 'cd x && rm -r y'",
    "zsh -c \"sh -c 'rm -R x'\"",
    "eval 'rm -rf build'",
    "$X -rf d",
    "$(echo rm) -rf d",
    "`echo rm` -rf d",
]
ALLOWED = [
    "rm file.txt",
    "rm -f file.txt",
    "rm -- -r",
    "rm -- x --recursive",
    "trash dir",
    "echo 'rm -rf build'",
    'echo "rm -rf build"',
    "grep -rn rm src",
    "find . -name '*.pyc' -delete",
    "git status",
    "cat rmlist.txt",
    "sh -c 'echo hi'",
    "echo $HOME -r",
]
BLOCKED_CODE = [
    "import shutil; shutil.rmtree('x')",
    "import os\nos.system('rm -rf build')",
    "import subprocess\nsubprocess.run(['rm', '-rf', 'x'])",
    "import os\nos.popen('rm -r x')",
]
ALLOWED_CODE = [
    "import subprocess\nsubprocess.run(['ls', '-l'])",
    "print('rm -rf build')",
]


def selftest():
    for c in BLOCKED:
        assert recursive_delete(c), c
    for c in ALLOWED:
        assert not recursive_delete(c), c
    for c in BLOCKED_CODE:
        assert blocked({"tool_input": {"code": c}}), c
    for c in ALLOWED_CODE:
        assert not blocked({"tool_input": {"code": c}}), c
    assert blocked({"tool_input": {"command": "sh -c 'rm -rf x'"}})
    print("selftest ok")


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        selftest()
        sys.exit(0)
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        payload = None
    # fail closed: a payload that does not parse is blocked
    if not isinstance(payload, dict) or blocked(payload):
        print(json.dumps({"action": "block", "message": MSG}))
        sys.exit(2)
