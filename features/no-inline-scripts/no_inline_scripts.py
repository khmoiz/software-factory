#!/usr/bin/env python3
"""pre_tool_call hook for worker and reviewer agents: block inline python code and heredocs.

Block (a) any word whose basename is python[0-9.]* followed by a -c flag cluster, anywhere in the raw line with
quotes, $, (, ), `, {, }, ;, |, & and newlines blanked, so no substitution or quoting hides it (a guard against
slips, not a sandbox: `echo python3 -c` is a harmless false block); (b) python with no script file in command
position (after VAR=x and wrappers) unless --version/-V/-h/--help/-m, with eval and sh -c strings parsed again;
(c) any unquoted heredoc.
The message points to a script file under ~/.hermes/cache/scratch. Install: see README.md. Exit 2 stops the call.
"""

import json
import os
import re
import shlex
import sys

MSG = (
    "Blocked by owner rule: no inline scripts (python -c, python reading stdin, heredoc <<). "
    "Write the script to ~/.hermes/cache/scratch/<name>.py and run the file: python3 ~/.hermes/cache/scratch/<name>.py."
)

SHELLS = {"sh", "bash", "zsh"}
WRAPPERS = {"env", "sudo", "command", "exec", "nice", "time", "xargs"}
INFO = {"--version", "-V", "-h", "--help", "-m"}
CONTROL = set("|&;()")
FLAGS = re.compile(r"(?:-([^WX-]*))?")  # short-flag cluster; -W/-X take a value, so stop there
HEREDOC = re.compile(r"(?<!<)<<(?!<)")
PYTHON = re.compile(r"python[0-9.]*$")
BLANK = str.maketrans({c: " " for c in "'\"$()`{};|&\n"})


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


def _python_inline(args, stdin):
    """True if python with these args runs code from -c, or from stdin when `stdin` is set."""
    i = 0
    while i < len(args):
        tok = args[i]
        flags = FLAGS.match(tok).group(1) or ""
        if set(tok) <= set("<>&"):
            i += 2  # redirect operator and its target
        elif tok.isdigit() and i + 1 < len(args) and args[i + 1][0] in "<>&":
            i += 1  # fd number before a redirect, e.g. 2>
        elif tok == "-":
            return stdin
        elif "c" in flags:
            return True
        elif tok in INFO or "m" in flags:
            return False  # info call or module run
        elif tok.startswith("-"):
            i += 2 if tok in ("-W", "-X") else 1
        else:
            return False  # first positional is the script file
    return stdin  # no script file: python reads code from stdin


def _simple_blocked(words):
    i = 0
    while i < len(words) and (
        re.match(r"\w+=", words[i])
        or words[i] in WRAPPERS
        or i
        and words[i - 1] in WRAPPERS | {"-n"}
        and (words[i].startswith("-") or words[i].isdigit())
    ):
        if words[i] in ("-v", "-V") and words[i - 1] == "command":
            return False  # command -v python3: a lookup, not a run
        i += 1
    if i == len(words):
        return False
    name, args = os.path.basename(words[i]), words[i + 1 :]
    if name == "eval" or " " in words[i]:  # " ": a quoted command line, e.g. env -S 'python3 -c 1'
        return _blocked_text(" ".join(words[i + (name == "eval") :]))
    if name.startswith("python"):
        return _python_inline(args, True)
    if name in SHELLS:
        for j, a in enumerate(args[:-1]):
            if a.startswith("-") and not a.startswith("--") and "c" in a:
                return _blocked_text(args[j + 1])
    return False


def _blocked_text(command):
    mask = _unquoted(command)
    if HEREDOC.search(mask):
        return True
    # an unquoted newline ends a command, like ';'
    command = "".join(";" if m == "\n" else c for c, m in zip(command, mask))
    try:
        lex = shlex.shlex(command, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        tokens = list(lex) + [";"]
    except ValueError:
        return True  # fail closed on unbalanced quotes
    words = []
    for tok in tokens:
        if tok and set(tok) <= CONTROL:
            if words and _simple_blocked(words):
                return True
            words = []
        else:
            words.append(tok)
    return False


def blocked(payload):
    args = payload.get("tool_input")
    if not isinstance(args, dict):
        args = {}
    command = str(args.get("command") or "")
    words = command.translate(BLANK).split()
    if any(PYTHON.match(os.path.basename(w)) and _python_inline(words[k + 1 :], False) for k, w in enumerate(words)):
        return True
    return _blocked_text(command)


if __name__ == "__main__":
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        payload = None
    # fail closed: a payload that does not parse is blocked
    if not isinstance(payload, dict) or blocked(payload):
        print(json.dumps({"action": "block", "message": MSG}))
        sys.exit(2)
