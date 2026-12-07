#!/usr/bin/env python3
"""pre_tool_call hook for worker and reviewer agents: block inline python code and heredocs.

Split the line into simple commands (|, ;, &&, ||, (, ), newline) and parse `...`, $(...), eval and
sh/bash/zsh -c strings the same way. Block (a) any word python* followed by a -c flag cluster, at any position
(a guard against slips, not a sandbox: `echo python3 -c` is a harmless false block); (b) python with no script
file in command position (after VAR=x and wrappers) unless --version/-V/-h/--help/-m; (c) any unquoted heredoc.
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
# shortcut: no nested `...` or $(...) inside one another; upgrade to a real parser if workers nest them
SUBST = re.compile(r"`([^`]*)`|\$\(([^()]*)\)")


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
    if any(
        os.path.basename(w).startswith("python") and _python_inline(words[k + 1 :], False) for k, w in enumerate(words)
    ):
        return True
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
    if any(_blocked_text(a or b) for a, b in SUBST.findall(command)):
        return True
    command = SUBST.sub(" x ", command)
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
