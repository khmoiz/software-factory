#!/usr/bin/env python3
"""Drift check for the reviewer brief: the repo template is the source, the live skill copy must match.

Usage:
  brief_drift.py [--live PATH]          exit 0 when equal; exit 1 and print the first different line
  brief_drift.py --write [--live PATH]  copy the repo template to the live path (the sync step)
"""

import argparse
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_TEMPLATE = os.path.join(HERE, "..", "templates", "reviewer-brief.md")


def live_default():
    """Live skill copy path. Read at call time so HOME changes apply."""
    return os.path.expanduser("~/.hermes/skills/software-development/pr-review-gate/templates/reviewer-brief.md")


def first_difference(repo_path, live_path):
    """Return None when the files are equal, else (line_no, repo_line, live_line)."""
    with open(repo_path) as f:
        repo_lines = f.read().splitlines()
    with open(live_path) as f:
        live_lines = f.read().splitlines()
    for i in range(max(len(repo_lines), len(live_lines))):
        a = repo_lines[i] if i < len(repo_lines) else "<missing>"
        b = live_lines[i] if i < len(live_lines) else "<missing>"
        if a != b:
            return i + 1, a, b
    return None


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--repo", default=REPO_TEMPLATE, help="source template (default: this factory checkout)")
    p.add_argument("--live", default=None, help="live skill copy of the template (default: the live skill path)")
    p.add_argument("--write", action="store_true", help="write the live copy from the repo template")
    a = p.parse_args(argv)
    if a.live is None:
        a.live = live_default()
    if a.write:
        os.makedirs(os.path.dirname(a.live), exist_ok=True)
        shutil.copyfile(a.repo, a.live)
        print(f"wrote {a.live} from {a.repo}")
        return 0
    if not os.path.exists(a.live):
        print(f"DRIFT: live copy missing: {a.live}")
        return 1
    diff = first_difference(a.repo, a.live)
    if diff is None:
        print("OK: live copy matches the repo template")
        return 0
    n, repo_line, live_line = diff
    print(f"DRIFT at line {n}:\n  repo: {repo_line}\n  live: {live_line}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
