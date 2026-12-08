#!/usr/bin/env python3
"""One-time step for #170: list the PRs that have an intervention or gate-override line, and would get the
`intervened` label. Dry run by default. --post adds the label (intervene.sh adds it for new lines).

Usage: label_intervened.py [--repo OWNER/NAME]... [--post]
Default repos: khmoiz/software-factory, khmoiz/loopview, khmoiz/monk.
"""

import argparse
import subprocess
import sys

import kpi

pr_report = kpi.pr_report
REPOS = ["khmoiz/software-factory", "khmoiz/loopview", "khmoiz/monk"]


def intervened(review):
    """PR numbers with at least one counted intervention or override line (trusted authors only)."""
    return sorted(n for n, p in review.items() if sum(pr_report.count_interventions(p["comments"])[0].values()))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--repo", action="append")
    ap.add_argument("--post", action="store_true")
    a = ap.parse_args(argv)
    total = 0
    for repo in a.repo or REPOS:
        nums = intervened(kpi.fetch_review(repo))
        total += len(nums)
        print(f"{repo}: {len(nums)} PR(s): {' '.join(f'#{n}' for n in nums)}")
        if a.post and nums:
            subprocess.run(
                ["gh", "label", "create", "intervened", "--repo", repo, "--force", "--color", "D93F0B"], check=True
            )
            for n in nums:
                subprocess.run(["gh", "pr", "edit", str(n), "--repo", repo, "--add-label", "intervened"], check=True)
    print(f"{'posted' if a.post else 'dry run'}: {total} PR(s) would get the label")
    return 0


if __name__ == "__main__":
    sys.exit(main())
