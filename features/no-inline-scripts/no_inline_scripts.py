#!/usr/bin/env python3
"""pre_tool_call hook for worker and reviewer agents: block inline python code and heredocs.

Blocks `python -c`, `python3 -c` (any python[version] with -c, flags before it allowed) and any `<<` heredoc.
The message points to a script file under ~/.hermes/cache/scratch. Install: see README.md. Exit 2 stops the call.
"""

import json
import os
import re
import shlex
import sys

MSG = (
    "Blocked by owner rule: no inline scripts (python -c, python3 -c, heredoc <<). "
    "Write the script to ~/.hermes/cache/scratch/<name>.py and run the file: python3 ~/.hermes/cache/scratch/<name>.py."
)

SHELLS = {"sh", "bash", "zsh"}
PY_NAME = re.compile(r"python(\d+(\.\d+)*)?$")
# `<<` or `<<-` heredoc; `<<<` here-string passes
HEREDOC = re.compile(r"(?<!<)<<(?!<)")


def _unquoted(command):
    """Blank quoted and escaped characters so a '<<' inside quotes is not a heredoc."""
    out, quote, esc = [], None, False
    for ch in command:
        if esc:
            esc = False
            out.append(" ")
        elif ch == "\\" and quote != "'":
            esc = True
            out.append(" ")
        elif quote:
            quote = None if ch == quote else quote
            out.append(" ")
        elif ch in "'\"":
            quote = ch
            out.append(" ")
        else:
            out.append(ch)
    return "".join(out)


def _c_index(tokens, i):
    """Index of the -c flag in the option run after tokens[i]; -1 if none or -m (module run)."""
    j = i + 1
    while j < len(tokens) and tokens[j].startswith("-") and tokens[j] != "-":
        tok = tokens[j]
        if tok.startswith("--"):
            j += 1
            continue
        for ch in tok[1:]:
            if ch == "c":
                return j
            if ch == "m":
                return -1
            if ch in "WX":
                break
        j += 2 if tok[1:] in ("W", "X") else 1
    return -1


CONTROL_CHARS = set("|&;()")
REDIRECT_CHARS = set("<>")


def _stdin_run(tokens, i):
    """True if the python at tokens[i] has no script file and no -m: it reads code from stdin."""
    j = i + 1
    while j < len(tokens):
        tok = tokens[j]
        if set(tok) <= CONTROL_CHARS:
            break
        if set(tok) <= REDIRECT_CHARS | {"&"} and set(tok) & REDIRECT_CHARS:
            j += 2  # redirect operator and its target file
            continue
        if tok.isdigit() and j + 1 < len(tokens) and set(tokens[j + 1]) <= REDIRECT_CHARS | {"&"}:
            j += 1  # fd number before a redirect, e.g. 2>
            continue
        if tok == "-":
            return True
        if tok in ("-W", "-X"):
            j += 2
            continue
        if tok.startswith("-") and not tok.startswith("--") and "m" in tok[1:]:
            return False  # module run, e.g. -u -m unittest
        if tok.startswith("-"):
            j += 1
            continue
        return False  # first positional is the script file
    return True


def _inline(tokens):
    for i, tok in enumerate(tokens):
        name = os.path.basename(tok)
        if not (PY_NAME.match(name) or name in SHELLS):
            continue
        if PY_NAME.match(name) and _stdin_run(tokens, i):
            return True
        j = _c_index(tokens, i)
        if j < 0:
            continue
        if PY_NAME.match(name):
            return True
        # sh -c / bash -c / zsh -c: the next token is a command string; check it too
        if j + 1 < len(tokens) and _blocked_text(tokens[j + 1]):
            return True
    return False


def _blocked_text(command):
    if HEREDOC.search(_unquoted(command)):
        return True
    # an unquoted newline ends a command, like ';'
    mask = _unquoted(command)
    command = "".join(";" if m == "\n" else c for c, m in zip(command, mask))
    try:
        lex = shlex.shlex(command, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        tokens = list(lex)
    except ValueError:
        return True  # fail closed on unbalanced quotes
    return _inline(tokens)


def blocked(payload):
    args = payload.get("tool_input")
    if not isinstance(args, dict):
        args = {}
    return _blocked_text(str(args.get("command") or ""))


if __name__ == "__main__":
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        payload = None
    # fail closed: a payload that does not parse is blocked
    if not isinstance(payload, dict) or blocked(payload):
        print(json.dumps({"action": "block", "message": MSG}))
        sys.exit(2)
