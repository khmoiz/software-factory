#!/usr/bin/env python3
"""Drift check for a verify skill: every feature-map row names a source path that must exist in the repo.

Usage:
  verify_drift.py <repo> [--skill PATH]   default skill: <repo>/skills/verify-*/SKILL.md (a worktree name can differ)
Exit 0 when every path exists; exit 1 and print the first missing path.
"""

import argparse
import glob
import os
import sys


def source_paths(skill_text):
    """Yield (feature, path) from the last column of the feature-map table."""
    in_map = False
    for line in skill_text.splitlines():
        if line.startswith("## "):
            in_map = line.strip() == "## Feature map"
            continue
        if not in_map or not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells[0] in ("Feature", "") or set(cells[0]) <= set("-: "):
            continue
        for path in cells[-1].split(","):
            yield cells[0], path.strip().strip("`")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("repo")
    p.add_argument("--skill", default=None)
    a = p.parse_args(argv)
    repo = os.path.abspath(a.repo)
    found = sorted(glob.glob(os.path.join(repo, "skills", "verify-*", "SKILL.md")))
    skill = a.skill or (found[0] if found else os.path.join(repo, "skills", "verify-<repo>", "SKILL.md"))
    if not os.path.exists(skill):
        print(f"DRIFT: skill missing: {skill}")
        return 1
    with open(skill) as f:
        rows = list(source_paths(f.read()))
    if not rows:
        print(f"DRIFT: no feature rows in {skill}")
        return 1
    for feature, path in rows:
        if not os.path.exists(os.path.join(repo, path)):
            print(f"DRIFT: feature '{feature}' names a missing path: {path}")
            return 1
    print(f"OK: {len(rows)} source path(s) exist")
    return 0


if __name__ == "__main__":
    sys.exit(main())
