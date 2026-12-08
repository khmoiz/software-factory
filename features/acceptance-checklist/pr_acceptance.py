#!/usr/bin/env python3
"""PR-body acceptance check: each acceptance item of the linked issue needs one Done: or Skipped: line.

Usage:
  pr_acceptance.py PR_BODY_FILE [--repo OWNER/REPO] [--issue-body FILE]

The linked issue is the first `Closes #N` or `Refs #N` (or `Refs owner/repo#N`) in the PR body; HTML
comments are ignored. Without --issue-body the issue body comes from `gh issue view`. Fails (exit 1)
when an item has no valid line, and when the body says `Closes` and has a `Skipped:` line.
A Done: line needs `Checked: <run>`; a Skipped: line needs `Reason: <why>`.
No linked issue: the check passes and says so.
A `Fixes-PR: #N` line must name a merged PR in --repo (checked with `gh pr view`).
"""

import argparse
import json
import re
import subprocess
import sys

LINK = re.compile(r"\b(Closes|Refs)\s+(?:([\w.-]+/[\w.-]+))?#(\d+)", re.I)
ITEM = re.compile(r"^\s*-\s*\[([ xX])\]\s+(.*\S)\s*$")
LINE = re.compile(r"^\s*(?:[-*]\s+)?(Done|Skipped):\s*(.*)$")
FIXES = re.compile(r"Fixes-PR: #(\d+)")
FIX_TITLE = re.compile(r"fix(\([^)]*\))?:")
SUPERSEDES = re.compile(r"Supersedes: #(\d+) Reason: (conflict|stale|scope|other)")


def norm(text):
    return re.sub(r"\s+", " ", text).strip().lower()


def strip_comments(text):
    # Linear scan: the regex `<!--.*?-->` is quadratic on many unclosed openers.
    out, i = [], 0
    while (start := text.find("<!--", i)) >= 0:
        end = text.find("-->", start + 4)
        if end < 0:
            break
        out.append(text[i:start])
        i = end + 3
    out.append(text[i:])
    return "".join(out)


def acceptance_items(issue_body, open_only=False):
    items, inside = [], False
    for line in issue_body.splitlines():
        if line.startswith("## "):
            inside = line.strip().lower() == "## acceptance"
            continue
        match = ITEM.match(line) if inside else None
        if match and not (open_only and match.group(1).lower() == "x"):
            items.append(match.group(2))
    return items


def check(pr_body, issue_body, issue_closed=False):
    """Problem messages; an empty list passes. A Refs PR needs lines only for open items of an open issue."""
    body = strip_comments(pr_body)
    entries = [m for m in (LINE.match(line) for line in body.splitlines()) if m]
    closes = any(m.group(1).lower() == "closes" for m in LINK.finditer(body))
    if issue_closed and not closes:
        return []
    problems = []
    for item in acceptance_items(issue_body, open_only=not closes):
        key = norm(" ".join(item.split()[:6]))
        hits = [m for m in entries if key in norm(m.group(2))]
        valid = [
            m
            for m in hits
            if (m.group(1) == "Done" and "Checked:" in m.group(2))
            or (m.group(1) == "Skipped" and "Reason:" in m.group(2))
        ]
        if not valid and any(m.group(1) == "Skipped" for m in hits):
            problems.append(f"Skipped: line for acceptance item needs `Reason: <why>`: {item}")
        elif not valid and any(m.group(1) == "Done" for m in hits):
            problems.append(f"Done: line for acceptance item needs `Checked: <run>`: {item}")
        elif not valid:
            problems.append(f"no Done:/Skipped: line for acceptance item: {item}")
    if closes and any(m.group(1) == "Skipped" for m in entries):
        problems.append("body says Closes and has a Skipped: line: use Refs or finish the item")
    return problems


def pr_state(number, repo):
    res = subprocess.run(
        ["gh", "pr", "view", number, "--repo", repo, "--json", "state", "-q", ".state"],
        capture_output=True,
        text=True,
    )
    return res.stdout.strip() if res.returncode == 0 and res.stdout.strip() else "UNKNOWN"


def fixes_problems(pr_body, repo, state_of, title=""):
    """Problem messages for `Fixes-PR` lines: one `Fixes-PR: #N` (merged, same repo) or `Fixes-PR: none`.

    A fix PR (title `fix:` or `fix(scope):`) must have the line.
    """
    lines = [line.strip() for line in strip_comments(pr_body).splitlines() if line.strip().startswith("Fixes-PR:")]
    if not lines:
        if FIX_TITLE.match(title):
            return [f"fix PR needs one line: `Fixes-PR: #N` (a merged PR in {repo}) or `Fixes-PR: none`."]
        return []
    problems = []
    if len(lines) > 1:
        problems.append(f"Fixes-PR: {len(lines)} lines found; keep one line.")
    for line in lines:
        if line == "Fixes-PR: none":
            continue
        match = FIXES.fullmatch(line)
        if match is None:
            problems.append(
                f"Fixes-PR line must read `Fixes-PR: #<number>` or `Fixes-PR: none` (alone on the line; put any reason on the next line); found `{line}`."
            )
            continue
        state = state_of(match.group(1), repo)
        if state != "MERGED":
            problems.append(f"Fixes-PR: #{match.group(1)} must name a merged PR in {repo}; found {state}.")
    return problems


def supersedes_problems(pr_body):
    """Problem messages for `Supersedes:` lines: each must read `Supersedes: #N Reason: <reason>` on one line."""
    problems = []
    for line in (raw.strip() for raw in strip_comments(pr_body).splitlines()):
        if line.startswith("Supersedes:") and SUPERSEDES.fullmatch(line) is None:
            problems.append(
                "Supersedes line must read `Supersedes: #<number> Reason: conflict|stale|scope|other` "
                f"(one line); found `{line}`."
            )
    return problems


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("pr_body")
    ap.add_argument("--repo", default="khmoiz/software-factory")
    ap.add_argument("--issue-body", help="issue body file (offline); default: gh issue view")
    ap.add_argument("--issue-closed", action="store_true", help="offline: the issue is closed")
    ap.add_argument("--title", default="", help="PR title; a `fix:` title requires a Fixes-PR line")
    args = ap.parse_args(argv)
    with open(args.pr_body, encoding="utf-8") as fh:
        pr_body = fh.read()
    fix_problems = fixes_problems(pr_body, args.repo, pr_state, args.title) + supersedes_problems(pr_body)
    for problem in fix_problems:
        print(f"FAIL {problem}")
    links = list(LINK.finditer(strip_comments(pr_body)))
    link = next((m for m in links if m.group(1).lower() == "closes"), links[0] if links else None)
    if link is None:
        print("no linked issue (Closes #N or Refs #N): acceptance check skipped")
        return 1 if fix_problems else 0
    repo = link.group(2) or args.repo
    closed = args.issue_closed
    if args.issue_body:
        with open(args.issue_body, encoding="utf-8") as fh:
            issue_body = fh.read()
    else:
        res = subprocess.run(
            ["gh", "issue", "view", link.group(3), "--repo", repo, "--json", "body,state"],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            print(f"cannot read issue #{link.group(3)} in {repo}: {res.stderr.strip()}")
            return 1
        data = json.loads(res.stdout)
        issue_body, closed = data["body"], data["state"] == "CLOSED"
    problems = check(pr_body, issue_body, issue_closed=closed)
    for problem in problems:
        print(f"FAIL {problem}")
    if not problems and not fix_problems:
        print(f"ok: acceptance items of {repo}#{link.group(3)} all have a line")
    return 1 if problems or fix_problems else 0


if __name__ == "__main__":
    sys.exit(main())
