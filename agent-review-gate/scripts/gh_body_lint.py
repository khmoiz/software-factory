#!/usr/bin/env python3
"""pre_tool_call hook for agents: block a GitHub post whose body fails ste-lint or holds a local path.

Checks `gh issue|pr create|comment|edit`, `gh pr review`, `gh release create|edit` and `gh api` body
fields. The body comes from --body-file / -F / --notes-file (a file) or --body / -b / --notes (text);
for `gh api` from -f/-F/--field/--raw-field body=... (`@file` reads a file) or --input file.
A relative file resolves against the payload cwd and each earlier `cd` or `pushd` in the command.
A stdin body, a missing file or a file written earlier in the same command blocks (write first).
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
        ("pr", "edit"), ("pr", "review"), ("release", "create"), ("release", "edit")}  # fmt: skip
FILE_FLAGS = {"--body-file", "-F", "--notes-file"}
TEXT_FLAGS = {"--body", "-b", "--notes"}
API_FIELDS = {"-f", "-F", "--field", "--raw-field"}
REDIRECTS = {">", ">>", ">|", "&>", "&>>"}
WRITE_FIRST = "Write the body file in an earlier command, then post it in its own command, so the text can be checked."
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


def _bodies(seg, api):
    """(name, text, path) for each body in one gh segment; text is None when the body is a file."""
    for j, tok in enumerate(seg):
        flag, eq, val = tok.partition("=") if tok.startswith("--") else (tok, "", "")
        if not eq and tok.startswith("-") and not tok.startswith("--"):
            short, joined = tok[:2], tok[2:]
            if short in FILE_FLAGS | TEXT_FLAGS | API_FIELDS and joined:
                flag, eq, val = short, "=", joined[1:] if joined.startswith("=") and len(short) == 2 else joined
        if not eq:
            if j + 1 >= len(seg):
                continue
            val = seg[j + 1]
        if api:
            if flag == "--input":
                yield val, None, val
            elif flag in API_FIELDS and val.startswith("body="):
                body = val[5:]
                if flag in {"-F", "--field"} and body.startswith("@"):
                    yield body[1:], None, body[1:]
                else:
                    yield "<body>", body, None
        elif flag in FILE_FLAGS:
            yield val, None, val
        elif flag in TEXT_FLAGS:
            yield "<body>", val, None


def findings(command, cwd=None):
    if "gh" not in command:
        return []
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|<>")
        lexer.whitespace_split = True
        tokens = [
            t.strip("()") or t for t in lexer
        ]  # `(gh ...)` subshell: the folder rule below covers the parentheses
    except ValueError:
        return ["<command>:0 parse-error"]  # fail closed
    base = Path(cwd or Path.cwd()).expanduser()
    out, seg, written, dirs = [], [], set(), []
    # subshells and command substitution can change the folder where we cannot follow: relative body paths need to be absolute
    uncertain_cwd = any(c in command for c in "()`")
    for tok in tokens + [";"]:
        if tok and set(tok) <= set(";&|"):
            if seg[:1] in (["cd"], ["pushd"], ["popd"]) and (tok not in (";", "&&") or "$" in " ".join(seg)):
                # `cd d &` / `cd d | ...` run in a subshell; `cd $D` goes to a folder we cannot know
                uncertain_cwd = True
            elif seg[:1] == ["cd"]:
                base = base / Path(seg[1] if len(seg) > 1 else "~").expanduser()
            elif seg[:1] == ["pushd"]:
                if len(seg) == 2 and not re.fullmatch(r"[+-]\d+", seg[1]):
                    dirs.append(base)
                    base = base / Path(seg[1]).expanduser()
                else:
                    uncertain_cwd = True
            elif seg[:1] == ["popd"] and dirs:
                base = dirs.pop()
            elif seg[:1] == ["popd"]:
                uncertain_cwd = True
            written |= {base / Path(seg[i + 1]).expanduser() for i, t in enumerate(seg[:-1]) if t in REDIRECTS}
            if seg[:1] == ["tee"]:
                written |= {base / Path(t).expanduser() for t in seg[1:] if not t.startswith("-")}
            gh = [i for i, t in enumerate(seg) if t.rsplit("/", 1)[-1] == "gh"]
            sub = tuple(seg[gh[0] + 1 : gh[0] + 3]) if gh else ()
            api = sub[:1] == ("api",)
            if sub in SUBS or api:
                for name, text, path in _bodies(seg[gh[0] + (2 if api else 3) :], api):
                    if path is not None:
                        if uncertain_cwd and not Path(path).expanduser().is_absolute():
                            out.append(f"{name}:0 use an absolute path")
                            continue
                        full = base / Path(path).expanduser()
                        try:
                            if path == "-" or full in written:
                                raise OSError
                            text = full.read_text(encoding="utf-8")
                        except OSError:
                            out.append(f"{name}:0 write-first")
                            continue
                    out += _lint(text, name)
            seg = []
        else:
            seg.append(tok)
    return out


def message(found):
    last = WRITE_FIRST if any(f.endswith(" write-first") for f in found) else "Fix the text, then post again."
    return "\n".join(found[:MAX_LINES] + [last])


def check(payload):
    """Block message, or None to allow."""
    if not isinstance(payload, dict):
        return "Hook payload is not JSON. " + message([])
    args = payload.get("tool_input")
    found = findings(str((args if isinstance(args, dict) else {}).get("command") or ""), payload.get("cwd"))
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
        assert findings(f"gh pr create -F {Path(d, 'missing.md')}") == [f"{Path(d, 'missing.md')}:0 write-first"]
        assert findings("gh issue comment 1 -F -") == ["-:0 write-first"]
        assert findings(f"cd {d} && gh pr review 1 -F bad.md", cwd="/") == ["bad.md:2 marketing-adjective"]
        assert findings(f"echo hi > {good} && gh pr comment 1 -F {good}") == [f"{good}:0 write-first"]
        assert findings(f"pushd {d} && gh pr comment 1 -F bad.md && popd && gh pr comment 1 -F {bad}") == [
            "bad.md:2 marketing-adjective",
            f"{bad}:2 marketing-adjective",
        ]
        assert findings(f"pushd {d} && gh pr comment 1 -F good.md && popd && gh pr comment 1 -F {good}") == []
        assert findings("gh api repos/o/r/issues/1/comments -f body='is seamless'") == ["<body>:1 marketing-adjective"]
        assert findings("gh api x -fbody='is seamless'") == ["<body>:1 marketing-adjective"]
        assert findings(f"gh api x -Fbody=@{bad}") == [f"{bad}:2 marketing-adjective"]
        assert findings("gh pr comment 1 -b'is seamless'") == ["<body>:1 marketing-adjective"]
        assert findings(f"gh pr comment 1 -F={good}") == []
        assert findings("gh api x -fbody='The tool runs in 2 s.'") == []
        for form in ("pushd", "pushd +1", "pushd -1"):
            assert findings(f"{form} && gh pr comment 1 -F good.md", d) == ["good.md:0 use an absolute path"]
            assert findings(f"{form} && gh pr comment 1 -F {good}", d) == []
        assert findings(f"gh api x -Fbody=@{good}") == []
        assert findings("gh pr comment 1 -b'The tool runs in 2 s.'") == []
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
