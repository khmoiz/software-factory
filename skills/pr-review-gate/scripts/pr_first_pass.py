#!/usr/bin/env python3
"""First-pass rate of a repo's PR review loop, from GitHub review comments (outside data, not agent claims).

Usage: pr_first_pass.py OWNER/REPO [OWNER/REPO ...]
A merged PR passes first time when no review comment has a `<role>: CHANGES` verdict on its first line.
PRs with no verdict line at all (chores, releases) are skipped. Reads the last 40 merged PRs per repo.
"""

import json
import re
import subprocess
import sys
from collections import Counter

VERDICT = re.compile(r"^\s*([A-Za-z /]+?)\s*:\s*(PASS|CHANGES)\b", re.M)


def gh(*a):
    return json.loads(subprocess.run(["gh", *a], capture_output=True, text=True, check=True).stdout)


def repo_stats(repo, n=40):
    prs = gh("pr", "list", "--repo", repo, "--state", "merged", "--limit", str(n), "--json", "number,mergedAt")
    rows = []
    for p in prs:
        bodies = gh("api", f"repos/{repo}/issues/{p['number']}/comments", "--paginate", "--jq", "[.[].body]")
        verdicts = [m for b in bodies for m in VERDICT.findall(b.split("\n", 1)[0])]
        if not verdicts:
            continue
        changes = sorted({r.strip() for r, v in verdicts if v == "CHANGES"})
        rows.append((p["number"], p["mergedAt"][:10], not changes, changes))
    return rows


assert VERDICT.findall("UI/UX: CHANGES")[0] == ("UI/UX", "CHANGES")
assert VERDICT.findall("security: PASS - x")[0][1] == "PASS"

if __name__ == "__main__":
    for repo in sys.argv[1:]:
        rows = repo_stats(repo)
        ok, last = sum(r[2] for r in rows), rows[:20]
        roles = Counter(c for r in rows for c in r[3])
        print(
            f"{repo}: reviewed PRs {len(rows)}, first pass {ok}/{len(rows)} = {ok / max(len(rows), 1):.0%}; "
            f"last 20: {sum(r[2] for r in last)}/{len(last)}; CHANGES by role: {dict(roles)}"
        )
