#!/usr/bin/env python3
"""pre_tool_call hook for worker and reviewer agents: refuse a merge or a hook skip outside the gate.

Refuse (a) `gh pr merge`, (b) `gh api` on a `pulls/<n>/merge` path, (c) `git commit` with --no-verify or a
short flag cluster that holds n, (d) `git push` with --no-verify. Permit the merge scripts: they run the gate in
their own process, and this hook does not see their child commands. Parse `$( )`, backticks, `eval` and
`sh -c` strings again. Text in the value of --body, --title or -m is data. A payload that does not parse is
refused. A seatbelt against common agent slips, not a sandbox (see README.md). Exit 2 stops the call.
"""

import json
import os
import re
import shlex
import sys

MERGE_MSG = (
    "Blocked by owner rule: no merge outside the gate. "
    "Merge with python3 merge_when_green.py or python3 merge_pr.py: they run the gate first."
)
HOOK_MSG = "Blocked by owner rule: no hook skip (--no-verify). Fix the cause of the failed hook, then try again."
PARSE_MSG = "Blocked by owner rule: the command could not be parsed. Write it as plain simple commands."

SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
GH_PR_SUBCOMMANDS = {
    "checks",
    "checkout",
    "close",
    "comment",
    "create",
    "diff",
    "edit",
    "list",
    "lock",
    "merge",
    "ready",
    "reopen",
    "revert",
    "review",
    "status",
    "unlock",
    "update-branch",
    "view",
}
WRAPPERS = {"env", "sudo", "command", "exec", "nice", "nohup", "time", "timeout", "xargs"}
CONTROL = set(";&|()")
ASSIGN = re.compile(r"\w+=")
PULL_MERGE = re.compile(r"pulls/\d+/merge")
SUBST = re.compile(r"`([^`]*)`|\$\(([^()]*)\)")
SHORT_CLUSTER = re.compile(r"-[A-Za-z]+$")
MAX_DEPTH = 3


def _skip_prefix(words):
    # VAR=x, wrappers, and the flags and numbers after a wrapper (timeout 30, env -i)
    i, wrapped = 0, False
    while i < len(words):
        w = words[i]
        if ASSIGN.match(w) or w in WRAPPERS:
            wrapped = wrapped or w in WRAPPERS
        elif not (wrapped and (w.startswith("-") or w.isdigit())):
            break
        i += 1
    return i


def _sub(args, valued):
    # the subcommand is the first word after global options; valued options take one argument
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in valued else 1
    return (args[i], args[i + 1 :]) if i < len(args) else ("", [])


def _simple(words, depth):
    i = _skip_prefix(words)
    if i == len(words):
        return None
    name, args = os.path.basename(words[i]), words[i + 1 :]
    if " " in words[i]:  # a quoted command line, e.g. env -S 'gh pr merge 5'
        return _check(words[i], depth + 1)
    if name == "eval":
        return _check(" ".join(args), depth + 1)
    if name in SHELLS:
        for j, a in enumerate(args[:-1]):
            if a.startswith("-") and not a.startswith("--") and "c" in a:
                return _check(args[j + 1], depth + 1)
        return None
    if name == "gh":
        # the subcommand is the first later word that names a gh pr subcommand; flags and their values are skipped
        later = args[args.index("pr") + 1 :] if "pr" in args else []
        if next((a for a in later if a in GH_PR_SUBCOMMANDS), "") == "merge":
            return MERGE_MSG
        if "api" in args and any(PULL_MERGE.search(a) for a in args):
            return MERGE_MSG
    if name == "git":
        sub, rest = _sub(args, {"-c", "-C", "--git-dir", "--work-tree", "--namespace"})
        if sub == "commit" and any(a == "--no-verify" or (SHORT_CLUSTER.match(a) and "n" in a) for a in rest):
            return HOOK_MSG
        if sub == "push" and "--no-verify" in rest:
            return HOOK_MSG
    return None


def _check(command, depth):
    if depth > MAX_DEPTH:
        return PARSE_MSG
    for m in SUBST.finditer(command):
        hit = _check(m.group(1) if m.group(1) is not None else m.group(2), depth + 1)
        if hit:
            return hit
    try:
        lex = shlex.shlex(command, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        tokens = list(lex) + [";"]
    except ValueError:
        return PARSE_MSG  # unbalanced quotes: fail closed
    words = []
    for tok in tokens:
        if tok and set(tok) <= CONTROL:
            hit = _simple(words, depth)
            if hit:
                return hit
            words = []
        else:
            words.append(tok)
    return None


def check(payload):
    """The block message for a hook payload, or None when the command passes."""
    args = payload.get("tool_input", {})
    if not isinstance(args, dict):
        return PARSE_MSG  # fail closed: a tool_input the guard cannot read
    # a backslash-newline joins two lines; then each other newline ends a command, like ';'
    command = str(args.get("command") or "").replace("\\\n", "").replace("\n", ";")
    return _check(command, 0)


# the four refuse forms and the two merge scripts, checked on each run
SELFTEST_REFUSE = [
    "gh pr merge 5 --squash",
    "gh api -X PUT repos/o/r/pulls/5/merge",
    "git commit -n -m x",
    "git push --no-verify",
]
SELFTEST_PERMIT = ["python3 x/merge_when_green.py o/r#5=t", "python3 x/merge_pr.py 5"]


def selftest():
    for c in SELFTEST_REFUSE:
        assert check({"tool_input": {"command": c}}), c
    for c in SELFTEST_PERMIT:
        assert not check({"tool_input": {"command": c}}), c
    print("selftest ok")


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        selftest()
        sys.exit(0)
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        payload = None
    # fail closed: a payload that does not parse is refused
    reason = PARSE_MSG if not isinstance(payload, dict) else check(payload)
    if reason:
        print(json.dumps({"action": "block", "message": reason}))
        sys.exit(2)
