#!/usr/bin/env python3
"""Print one status row per registered repo. Read-only: uses gh api. Cells that fail with 403/404 show n/a."""

import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent  # the baseline/ folder
BRANCH = "main"
DRIFT_WORKFLOW = "drift.yml"
NA = "n/a"
HEADER = ["repo", "baseline", "protected", "required checks", "dependabot", "code-scan", "secret-scan", "drift"]


class GhError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def gh(args):
    proc = subprocess.run(["gh", *args], capture_output=True, text=True)
    if proc.returncode:
        found = re.search(r"HTTP (\d{3})", proc.stderr)
        raise GhError(int(found.group(1)) if found else 0, proc.stderr.strip())
    return proc.stdout


def na(err):
    """Log errors other than 403/404 to stderr, and return the n/a cell."""
    if err.status not in (403, 404):
        print(f"warning: {err.message}", file=sys.stderr)
    return NA


def protection(repo):
    try:
        data = json.loads(gh(["api", f"repos/{repo}/branches/{BRANCH}/protection"]))
    except GhError as err:
        if "Branch not protected" in err.message:
            return "n", "-"
        return na(err), NA
    contexts = (data.get("required_status_checks") or {}).get("contexts") or []
    return "y", ",".join(contexts) or "none"


def alert_count(repo, endpoint):
    """Count open alerts across pages: gh prints one length per page."""
    try:
        out = gh(["api", "--paginate", f"repos/{repo}/{endpoint}?state=open&per_page=100", "--jq", "length"])
    except GhError as err:
        return na(err)
    return str(sum(int(line) for line in out.split()))


def drift_result(repo):
    try:
        runs = json.loads(
            gh(["run", "list", "-R", repo, "--workflow", DRIFT_WORKFLOW, "--limit", "1", "--json", "conclusion,status"])
            or "[]"
        )
    except GhError as err:
        return na(err)
    if not runs:
        return "none"
    return runs[0].get("conclusion") or runs[0].get("status") or NA


def status_row(repo, baseline):
    prot, checks = protection(repo)
    return [
        repo,
        baseline or "-",
        prot,
        checks,
        alert_count(repo, "dependabot/alerts"),
        alert_count(repo, "code-scanning/alerts"),
        alert_count(repo, "secret-scanning/alerts"),
        drift_result(repo),
    ]


def load_projects(path=BASE / "projects.toml"):
    return tomllib.loads(path.read_text())["project"]


def render(rows):
    widths = [max(len(str(r[i])) for r in [HEADER, *rows]) for i in range(len(HEADER))]
    lines = [rows_line(HEADER, widths)] + [rows_line(r, widths) for r in rows]
    return "\n".join(lines)


def rows_line(cells, widths):
    return "  ".join(str(c).ljust(w) for c, w in zip(cells, widths)).rstrip()


def main():
    rows = [status_row(p["repo"], p["baseline"]) for p in load_projects()]
    print(render(rows))


if __name__ == "__main__":
    main()
