#!/usr/bin/env python3
"""PR-body acceptance check: each acceptance item of the linked issue needs one Done: or Skipped: line.

Usage:
  pr_acceptance.py PR_BODY_FILE [--repo OWNER/REPO] [--issue-body FILE]

The linked issue is the first `Closes #N` or `Refs #N` (or `Refs owner/repo#N`) in the PR body; HTML
comments are ignored. Without --issue-body the issue body comes from `gh issue view`. Fails (exit 1)
when an item has no valid line, and when the body says `Closes` and has a `Skipped:` line.
No linked issue: the check passes and says so.
"""

import argparse
import re
import subprocess
import sys

LINK = re.compile(r"\b(Closes|Refs)\s+(?:([\w.-]+/[\w.-]+))?#(\d+)", re.I)
ITEM = re.compile(r"^\s*-\s*\[[ xX]\]\s+(.*\S)\s*$")
LINE = re.compile(r"^\s*(?:[-*]\s+)?(Done|Skipped):\s*(.*)$")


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


def acceptance_items(issue_body):
    items, inside = [], False
    for line in issue_body.splitlines():
        if line.startswith("## "):
            inside = line.strip().lower() == "## acceptance"
            continue
        match = ITEM.match(line) if inside else None
        if match:
            items.append(match.group(1))
    return items


def check(pr_body, issue_body):
    """Problem messages; an empty list passes."""
    body = strip_comments(pr_body)
    entries = [m for m in (LINE.match(line) for line in body.splitlines()) if m]
    problems = []
    for item in acceptance_items(issue_body):
        key = norm(" ".join(item.split()[:6]))
        hits = [m for m in entries if key in norm(m.group(2))]
        valid = [
            m
            for m in hits
            if (m.group(1) == "Done" and "Checked:" in m.group(2))
            or (m.group(1) == "Skipped" and "Reason:" in m.group(2))
        ]
        if not valid:
            problems.append(f"no Done:/Skipped: line for acceptance item: {item}")
    closes = any(m.group(1).lower() == "closes" for m in LINK.finditer(body))
    if closes and any(m.group(1) == "Skipped" for m in entries):
        problems.append("body says Closes and has a Skipped: line: use Refs or finish the item")
    return problems


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("pr_body")
    ap.add_argument("--repo", default="khmoiz/software-factory")
    ap.add_argument("--issue-body", help="issue body file (offline); default: gh issue view")
    args = ap.parse_args(argv)
    with open(args.pr_body, encoding="utf-8") as fh:
        pr_body = fh.read()
    links = list(LINK.finditer(strip_comments(pr_body)))
    link = next((m for m in links if m.group(1).lower() == "closes"), links[0] if links else None)
    if link is None:
        print("no linked issue (Closes #N or Refs #N): acceptance check skipped")
        return 0
    repo = link.group(2) or args.repo
    if args.issue_body:
        with open(args.issue_body, encoding="utf-8") as fh:
            issue_body = fh.read()
    else:
        res = subprocess.run(
            ["gh", "issue", "view", link.group(3), "--repo", repo, "--json", "body", "-q", ".body"],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            print(f"cannot read issue #{link.group(3)} in {repo}: {res.stderr.strip()}")
            return 1
        issue_body = res.stdout
    problems = check(pr_body, issue_body)
    for problem in problems:
        print(f"FAIL {problem}")
    if not problems:
        print(f"ok: acceptance items of {repo}#{link.group(3)} all have a line")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
