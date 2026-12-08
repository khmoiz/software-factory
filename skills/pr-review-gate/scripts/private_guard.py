#!/usr/bin/env python3
"""Block real local data from text that goes to GitHub (posts, PR diffs).

Usage: private_guard.py <file>   (a PR diff or post body; '-' reads stdin)
Exit 1 and print "<kind> line <n>" for each hit. Never prints the matched value.

Real values come from this machine at run time: Hermes session ids, titles and folders (state.db, read only),
Claude Code and Codex session ids and project names, user name, host names, git emails.
Synthetic test data does not match: it is not in these sources.
"""

import re
import socket
import sqlite3
import subprocess
import sys
from pathlib import Path

HOME = Path.home()
MIN_TITLE = 12  # shorter titles ("status", "fix tests") are common words, not identifying

GENERIC = [
    # Local part needs a letter or digit, so code like "+@pytest.mark.x" or "@types/node" never matches.
    # Exemptions end at a real domain end, so "a@example.com.evil.io" is still caught.
    # RFC 2606 reserved TLDs (.test .example .invalid .localhost) never route, so test fixtures may use them.
    (
        "email",
        re.compile(
            r"[A-Za-z0-9][A-Za-z0-9._%+-]*@(?!(?:example\.(?:com|org|net|invalid)|users\.noreply\.github\.com|(?:[A-Za-z0-9-]+\.)*(?:test|example|invalid|localhost))(?![A-Za-z0-9.-]))[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
            re.I,
        ),
    ),
    ("hermes-session-id", re.compile(r"\blocal-[0-9a-f]{32,}\b")),
]
PUBLIC_ADDRESSES = {"git@github.com", "noreply@github.com"}  # service addresses, not a person's


def run(*cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def real_values():
    """(kind, value) pairs that must never reach GitHub."""
    vals = []
    db = HOME / ".hermes" / "state.db"
    if db.exists():
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        for sid, title, cwd in con.execute("select id, title, cwd from sessions"):
            vals.append(("session-id", sid))
            if title and len(title.strip()) >= MIN_TITLE:
                vals.append(("session-title", title.strip()))
            if cwd and cwd not in (str(HOME), "/"):
                vals.append(("session-folder", cwd))
        con.close()
    for p in (HOME / ".claude" / "projects").glob("*"):
        vals.append(("claude-project", p.name))
        vals += [("claude-session-id", f.stem) for f in p.glob("*.jsonl")]
    for f in (HOME / ".codex" / "sessions").rglob("*.jsonl"):
        m = re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", f.name)
        if m:
            vals.append(("codex-session-id", m.group(0)))
    user = HOME.name
    vals += [("user-name", user), ("home-path", str(HOME))]
    for h in {socket.gethostname(), run("scutil", "--get", "ComputerName"), run("scutil", "--get", "LocalHostName")}:
        if h and len(h) >= 4:
            vals.append(("host-name", h))
    for e in set(run("git", "config", "--global", "--get-all", "user.email").splitlines()):
        if e and not e.endswith(("users.noreply.github.com", "example.invalid")):
            vals.append(("git-email", e))
    return [(k, v) for k, v in vals if v and len(v) >= 4]


SELF_LINES = {
    "+++ b/skills/pr-review-gate/scripts/private_guard.py",
    "+++ b/skills/pr-review-gate/scripts/test_private_guard.py",
}  # whole +++ line equality only; no inline opt-out marker


def skip_own_files(lines):
    """Blank the diff sections of the guard's own files, keeping line numbers."""
    out, skip, header = [], False, False
    for line in lines:
        if line.startswith("diff --git "):
            skip, header = False, True
        elif line.startswith("@@"):
            header = False  # a "+++" line in a hunk is content, not a path
        elif header and line.startswith("+++ "):
            skip = line in SELF_LINES
        out.append("" if skip else line)
    return out


def hits(text, values):
    found = []
    # split on \n only: splitlines() also splits on \f, \v and \x1c-\x1e, so file content could fake a +++ header
    lines = skip_own_files(text.split("\n"))
    for kind, rx in GENERIC:
        found += [
            (kind, i)
            for i, ln in enumerate(lines, 1)
            if any(m.group(0) not in PUBLIC_ADDRESSES for m in rx.finditer(ln))
        ]
    for kind, v in values:
        rx = re.compile(r"(?<![A-Za-z0-9])" + re.escape(v) + r"(?![A-Za-z0-9])")
        found += [(kind, i) for i, ln in enumerate(lines, 1) if v in ln and rx.search(ln)]
    return sorted(set(found), key=lambda x: x[1])


def self_test():
    vals = [("session-id", "abc123-real"), ("session-title", "Fix the payment flow for Acme"), ("user-name", "someone")]
    t = "ok line\nsee abc123-real here\nFix the payment flow for Acme\nsomeone wrote\nsomeoneelse ok\nme@corp.io\nbot@example.invalid"
    got = hits(t, vals)
    assert ("session-id", 2) in got and ("session-title", 3) in got and ("user-name", 4) in got, got
    assert not any(i == 5 for _, i in got), got  # word boundary: no hit inside a longer word
    assert ("email", 6) in got and not any(i == 7 for _, i in got), got
    assert not hits("clone git@github.com:o/r.git", []), "service address is not personal"
    for code in (
        '+@pytest.mark.parametrize("inner", [',
        '+@app.post("/x")',
        "+@click.group()",
        "+@javax.inject.Named",
        "+@types/node",
        "+@media.screen",
        "+@khmoiz",
        "+ * @param x",
    ):
        assert not hits(code, []), code
    for fixture in ('"user.email=t@example.test"', "a@b.example", "ci@runner.localhost"):
        assert not hits(fixture, []), fixture
    for addr in ("me+tag@corp.io", "+tag1@x.com", "_x@corp.io", "+a@b.co", "a@example.com.evil.io", "a@x.test.evil.io"):
        assert hits(addr, []), addr
    assert not hits("x@example.com and 1+id@users.noreply.github.com", [])


def main():
    self_test()
    if len(sys.argv) != 2:
        sys.exit("usage: private_guard.py <file|->")
    # bytes, not text mode: text mode turns a bare \r into \n, so file content could fake a +++ header
    raw = sys.stdin.buffer.read() if sys.argv[1] == "-" else Path(sys.argv[1]).read_bytes()
    text = raw.decode("utf-8", errors="replace")
    found = hits(text, real_values())
    for kind, line in found:
        print(f"{kind} line {line}")
    if found:
        print("BLOCKED: real local data (values not shown)")
        sys.exit(1)


if __name__ == "__main__":
    main()
