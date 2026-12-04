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
CODE = re.compile(r"\b(?:rmtree|removedirs)\b")
CODE_EXEC = re.compile(r"os\.system|subprocess|popen", re.I)
QUOTED = re.compile(r"""'([^']*)'|"([^"]*)\"""")
LIST = re.compile(r"[\[(]([^\[\]()]*)[\])]")
SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
INTERPRETERS = re.compile(r"\b(?:python[\d.]*|perl|node)\b")
# allowlist: (command, subcommand sets, flags) whose value is data, not a command
DATA_FLAGS = [
    ("gh", ({"issue", "pr"}, {"comment", "create", "edit"}), {"--body", "-b", "--title", "-t"}),
    ("git", ({"commit"},), {"-m", "--message"}),
    ("git", ({"tag"},), {"-m"}),
    ("base", ({"decision"}, {"log"}), {"--decision", "--rationale", "--recall"}),
    ("base", ({"task"}, {"add", "update"}), {"-n", "--name", "--description", "--notes"}),
]
PRINTERS = {"echo", "printf"}
SEP_CHARS = set(";&|")
MAX_DEPTH = 3


def _name(tok):
    # <( and >( are process substitution: the shell runs the text inside
    return tok.lstrip("<>$({`").rstrip(")}`").rsplit("/", 1)[-1]


def _recursive_flag(args):
    for arg in args:
        if arg == "--":
            return False
        if arg == "--recursive" or (arg.startswith("-") and not arg.startswith("--") and "r" in arg.lower()):
            return True
    return False


def _var_arg(args):
    # shortcut: any $ or backtick argument to rm is blocked, quoted or not, since its value may be a flag; over-blocks rm "$f"; upgrade when rm can be checked at runtime
    for arg in args:
        if arg == "--":
            return False
        if "$" in arg or "`" in arg:
            return True
    return False


def _recursive_rm(tokens):
    return any(
        _name(t) == "rm" and (_recursive_flag(tokens[i + 1 :]) or _var_arg(tokens[i + 1 :]))
        for i, t in enumerate(tokens)
    )


def _strings(text):
    return [a or b for a, b in QUOTED.findall(text)]


def _find_delete_dirs(tokens):
    # find -delete is allowed only when every -type test is f and there is no -o/-or/!/-not branch
    if "find" not in tokens or "-delete" not in tokens:
        return False
    types = [b for a, b in zip(tokens, tokens[1:]) if a == "-type"]
    return not types or any(t != "f" for t in types) or bool({"-o", "-or", "!", "-not"} & set(tokens))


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
        elif name == "env":
            # env -S / --split-string runs its string as a command: check it too
            for j, arg in enumerate(segment[i + 1 :], start=i + 1):
                if arg == "--split-string" and j + 1 < len(segment):
                    split = segment[j + 1]
                elif arg.startswith("--split-string="):
                    split = arg.split("=", 1)[1]
                elif arg.startswith("-") and not arg.startswith("--") and "S" in arg:
                    # S anywhere in a short-option group (-S, -iS, -vS'...'): the rest, or the next arg, is the string
                    split = arg[arg.index("S") + 1 :] or (segment[j + 1] if j + 1 < len(segment) else "")
                else:
                    continue
                if recursive_delete(split, depth + 1):
                    return True
        elif name == "eval" and recursive_delete(" ".join(segment[i + 1 :]), depth + 1):
            return True
        elif INTERPRETERS.fullmatch(name):
            # python -c / perl -e / node -e, attached (-c"...") or not: the text is code, checked as code
            for j, arg in enumerate(segment[i + 1 :], start=i + 1):
                if arg[:2] in ("-c", "-e"):
                    code = arg[2:] or (segment[j + 1] if j + 1 < len(segment) else "")
                    if _code_blocked(code, depth + 1):
                        return True
                    break
    return False


def _data_indexes(segment):
    # indexes of tokens that are an allowlisted flag value (--body x, --body=x)
    name = _name(segment[0])
    out = set()
    for cmd, subs, flags in DATA_FLAGS:
        if name != cmd or len(segment) <= len(subs) or any(segment[k + 1] not in sub for k, sub in enumerate(subs)):
            continue
        for j, tok in enumerate(segment):
            if tok in flags:
                out.add(j + 1)
            elif "=" in tok and tok.split("=", 1)[0] in flags:
                out.add(j)
    return out


def _quoted_args(segment, depth, piped=False):
    # a token with whitespace was quoted: check it as a command, unless it is allowlisted data or echo text;
    # data holding $( or a backtick is expanded by the shell, so it is checked as a command too
    # echo text is data only on a line with no pipe: `echo "..." | sh` runs it
    # shortcut: the lexer drops the quote type, so single-quoted '$(...)' data is over-blocked; upgrade if it bites
    printer = _name(segment[0]) in PRINTERS and not piped
    data = _data_indexes(segment)
    for j, tok in enumerate(segment[1:], start=1):
        text = tok.split("=", 1)[-1].lstrip("!")  # key="cmd" and git alias "!cmd" forms
        if printer or j in data:
            if ("$(" in tok or "`" in tok) and recursive_delete(tok, depth + 1):
                return True
        elif any(c.isspace() for c in tok) and recursive_delete(text, depth + 1):
            return True
    return False


def _check_segment(segment, depth, piped=False):
    if not segment:
        return False
    # shortcut: any $ or backtick command word followed by a recursive flag is blocked, even if it is not rm
    if segment[0][:1] in ("$", "`") and _recursive_flag(segment[1:]):
        return True
    return (
        _recursive_rm(segment)
        or _find_delete_dirs(segment)
        or _nested(segment, depth)
        or _quoted_args(segment, depth, piped)
    )


def recursive_delete(command, depth=0):
    """True when a shell command text contains a recursive delete."""
    # the code-word match runs only on code: interpreter -c/-e text and heredocs fed to an interpreter
    if depth > MAX_DEPTH:
        return True
    if INTERPRETERS.search(command) and "<<" in command and _code_blocked(command, depth):
        return True  # interpreter heredoc body is code, quotes included
    for line in command.splitlines():
        try:
            lexer = shlex.shlex(line, posix=True, punctuation_chars=";&|")
            lexer.whitespace_split = True
            tokens = list(lexer)
        except ValueError:
            tokens = line.split()
        # split on command separators so each command is checked on its own
        piped = any(tok and set(tok) <= SEP_CHARS and "|" in tok for tok in tokens)
        segment = []
        for tok in tokens + [";"]:
            if tok and set(tok) <= SEP_CHARS:
                if _check_segment(segment, depth, piped):
                    return True
                segment = []
            else:
                segment.append(tok)
    return False


def _code_blocked(text, depth=0):
    # code payloads (execute_code, or python -c / perl -e inside a terminal command)
    if depth > MAX_DEPTH or CODE.search(text):
        return True
    if CODE_EXEC.search(text):
        # string literals are shell text; list-form subprocess args are checked as tokens
        for lit in _strings(text):
            if recursive_delete(lit, depth + 1):
                return True
        for inner in LIST.findall(text):
            if _recursive_rm(_strings(inner)):
                return True
    return False


def blocked(payload):
    args = payload.get("tool_input")
    if not isinstance(args, dict):
        args = {}
    code = str(args.get("code") or "")
    return _code_blocked(code) or recursive_delete(str(args.get("command") or ""))


BLOCKED = [
    "rm -rf build",
    "rm -fr build",
    "rm -r build",
    "rm -R build",
    "rm --recursive build",
    "cd x && rm -rf y",
    "ls | xargs rm -r",
    "find . -type d -name cache -delete",
    "find d -type f -delete -o -type d -delete",
    "find d -type f -delete -or -delete",
    "find d ! -type d -delete",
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
    "find build -delete",
    "find . -delete",
    "find . -type d -name cache -delete",
    'env -S "rm -rf x"',
    "env -S'rm -rf x'",
    "env --split-string='rm -rf x'",
    "env -iS 'rm -rf x'",
    "env -i -S 'rm -rf x'",
    "env -vS'rm -rf x'",
    "env --split-string 'rm -rf x'",
    "env -i -S 'sh -c \"rm -R x\"'",
    "X=-rf; rm $X d",
    "rm $(echo -rf) d",
    "rm `echo -rf` d",
    'rm "$f" d',  # over-block by design: a quoted variable may hold a flag
    'echo "rm -rf x" | sh',  # #51 round 2: echo text piped into a shell runs
    "printf 'rm -rf x' | bash",
    "cat <(rm -rf x)",  # process substitution runs its text
    "gh issue comment 1 --body-file <(rm -rf x)",
    "diff >(rm -rf x) y",
]
BLOCKED_TERMINAL = [
    "python3 -c \"import shutil; shutil.rmtree('x')\"",
    "python3 -c \"import os; os.system('rm -rf x')\"",
    "python3 -c \"import os; os.removedirs('x')\"",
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
    "find . -type f -name '*.pyc' -delete",
    "git status",
    "cat rmlist.txt",
    "sh -c 'echo hi'",
    "echo $HOME -r",
    "rm -- $f",
    "env -S 'echo hi'",
    "env FOO=1 ls",
    "echo rmtree",  # the code-word match runs only on code (#50 review)
    'base task update x --description "drop rm -rf x"',  # #51 round 2: base task text is data
    'base task add -n "no rm -rf" --notes "use trash, not rm -rf"',
    'echo "rm -rf build" > notes.txt',  # no pipe: echo text stays data
]
BLOCKED_CODE = [
    "import shutil; shutil.rmtree('x')",
    "import os\nos.system('rm -rf build')",
    "import subprocess\nsubprocess.run(['rm', '-rf', 'x'])",
    "import os\nos.popen('rm -r x')",
    "from shutil import rmtree\nrmtree('x')",
    "import shutil as s\ns.rmtree('x')",
    "import os\nos.removedirs('x')",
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
    for c in BLOCKED_TERMINAL:
        assert blocked({"tool_input": {"command": c}}), c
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
