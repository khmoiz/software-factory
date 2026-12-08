#!/usr/bin/env python3
"""Loop KPIs per repo and a total row (issue #167), from the verdict file and `gh`.

Usage:
  kpi.py [--json] [--repo OWNER/NAME]... [--verdicts PATH] [--clone-root DIR]

Default repos: every repo in the verdict file. Per PR, the last record in the file counts.
A record with no `interventions` field takes the count from the PR comments. With no comments read, it is unknown, not 0.
"""

import argparse
import datetime as dt
import json
import math
import os
import statistics
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "agent-review-gate", "scripts"))
import pr_report  # noqa: E402
import rejections  # noqa: E402

DEFAULT_VERDICTS = os.path.expanduser("~/.local/state/software-factory/verdicts.jsonl")
TOKENS = "see loopview #432"


def load_records(path):
    """(repo, pr) -> last record for that PR."""
    out = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                rec = json.loads(line)
                out[(rec["repo"], rec["pr"])] = rec
    return out


def valid_catch(pr):
    """(CHANGES verdicts, valid ones) for one PR from `gh pr list` comments and commits.

    A CHANGES verdict is valid when a commit lands after it and no gate override comes after it.
    Every other CHANGES verdict counts as overruled.
    shortcut: a later commit stands in for "a fix commit and a test"; it does not check that the commit
    touches the blocker or adds a test. Upgrade when reviewers or workers tag the fix commit with the verdict.
    """
    commits = [c.get("committedDate") for c in pr.get("commits") or [] if c.get("committedDate")]
    comments = [c for c in pr.get("comments") or [] if pr_report.trusted(c) and not pr_report.is_bot(c)]
    overrides = [
        c["createdAt"]
        for c in comments
        if any(pr_report.OVERRIDE_RE.match(ln) for ln in (c.get("body") or "").splitlines())
    ]
    total = valid = 0
    for c in comments:
        found = pr_report.verdict_line(c.get("body"))
        if found and found[1] == "CHANGES":
            total += 1
            at = c["createdAt"]
            valid += any(t > at for t in commits) and not any(t > at for t in overrides)
    return total, valid


def row(records, prs, rej):
    """One KPI row. records: this repo's last record per PR. prs: gh PR dicts. rej: rejections.compute output."""
    merged = {p["number"] for p in prs if p.get("mergedAt")}
    named = {int(n) for p in prs for n in rejections.FIXES.findall(p.get("body") or "")}
    changes = valid = 0
    for p in prs:
        t, v = valid_catch(p)
        changes, valid = changes + t, valid + v
    rounds = [max(r["round"].values()) for r in records if r.get("round")]
    by_num = {p["number"]: p for p in prs}
    known = []
    for r in records:
        counts = r.get("interventions")
        if not isinstance(counts, dict) and "comments" in by_num.get(r["pr"], {}):
            counts = pr_report.count_interventions(by_num[r["pr"]]["comments"])[0]
        if isinstance(counts, dict):
            known.append(sum(counts.values()))
    judged = [r for r in records if r.get("first_pass") is not None]
    causes = {}
    for r in judged:
        if r.get("first_reject_cause"):
            causes[r["first_reject_cause"]] = causes.get(r["first_reject_cause"], 0) + 1
    return {
        "merged": len(merged),
        "escaped": len(named & merged),
        "opened": rej["opened"],
        "rejected": rej["rejected"],
        "merged_older_7d": rej["merged_older_7d"],
        "still_merged_7d": rej["still_merged_7d"],
        "changes": changes,
        "valid_catch": valid,
        "rounds": rounds,
        "interventions": known,
        "interventions_unknown": len(records) - len(known),
        "first_pass_prs": len(judged),
        "first_pass": sum(1 for r in judged if r["first_pass"]),
        "causes": causes,
    }


def total(rows):
    out = {}
    for r in rows:
        for k, v in r.items():
            if isinstance(v, dict):
                d = out.setdefault(k, {})
                for kk, n in v.items():
                    d[kk] = d.get(kk, 0) + n
            else:
                out[k] = out.get(k, [] if isinstance(v, list) else 0) + v
    return out


def ratio(a, b):
    return a / b if b else None


def p90(xs):
    return sorted(xs)[math.ceil(0.9 * len(xs)) - 1] if xs else None


def kpis(r):
    """Counts -> the #167 KPIs."""
    return {
        "escaped_defects": ratio(r["escaped"], r["merged"]),
        "escaped": r["escaped"],
        "merged": r["merged"],
        "rejection_rate": ratio(r["rejected"], r["opened"]),
        "rejected": r["rejected"],
        "opened": r["opened"],
        "still_merged_7d": ratio(r["still_merged_7d"], r["merged_older_7d"]),
        "valid_catch_rate": ratio(r["valid_catch"], r["changes"]),
        "changes_verdicts": r["changes"],
        "rounds_median": statistics.median(r["rounds"]) if r["rounds"] else None,
        "rounds_p90": p90(r["rounds"]),
        "interventions_count": sum(r["interventions"]),
        "interventions_mean": ratio(sum(r["interventions"]), len(r["interventions"])),
        "interventions_unknown_prs": r["interventions_unknown"],
        "tokens_per_merged_pr": TOKENS,
        "first_pass_rate": ratio(r["first_pass"], r["first_pass_prs"]),
        "first_pass_prs": r["first_pass_prs"],
        "first_reject_causes": dict(sorted(r["causes"].items(), key=lambda kv: -kv[1])),
    }


REVIEW_QUERY = """query($owner: String!, $name: String!, $endCursor: String) {
  repository(owner: $owner, name: $name) {
    pullRequests(first: 50, after: $endCursor) {
      pageInfo { hasNextPage endCursor }
      nodes { number
        comments(first: 100) { nodes { body createdAt authorAssociation author { login } } }
        commits(last: 100) { nodes { commit { committedDate } } } }
    }
  }
}"""


def fetch_review(repo):
    """PR number -> {comments, commits} in the `gh pr list --json` shape (gh pr list hits the GraphQL node cap)."""
    owner, name = repo.split("/")
    # shortcut: reads the first 100 comments and last 100 commits per PR, page them when a PR passes 100.
    args = [
        "gh",
        "api",
        "graphql",
        "--paginate",
        "-f",
        f"query={REVIEW_QUERY}",
        "-F",
        f"owner={owner}",
        "-F",
        f"name={name}",
    ]
    args += ["--jq", ".data.repository.pullRequests.nodes[]"]
    out = subprocess.run(args, capture_output=True, text=True)
    if out.returncode:
        raise SystemExit(f"gh api graphql {repo} failed: {out.stderr.strip()}")
    review = {}
    for line in out.stdout.splitlines():
        p = json.loads(line)
        review[p["number"]] = {
            # REST comment shape, so pr_report.trusted, is_bot and count_interventions read it
            "comments": [
                {
                    "body": c["body"],
                    "createdAt": c["createdAt"],
                    "author_association": c.get("authorAssociation"),
                    "user": {"login": (c.get("author") or {}).get("login", "")},
                }
                for c in p["comments"]["nodes"]
            ],
            "commits": [n["commit"] for n in p["commits"]["nodes"]],
        }
    return review


def pct(x):
    return "n/a" if x is None else f"{x:.0%}"


def num(x):
    return "n/a" if x is None else f"{x:g}" if isinstance(x, (int, float)) else str(x)


def table(result):
    head = "| Repo | Escaped | Rejection | Merged 7d | Valid catch | Rounds med/p90 | Interventions mean (count, unknown) | Tokens | First pass | Top causes |"
    lines = [head, "|" + "---|" * 10]
    for repo, k in result.items():
        causes = ", ".join(f"{c} {n}" for c, n in list(k["first_reject_causes"].items())[:3])
        lines.append(
            f"| {repo} | {pct(k['escaped_defects'])} ({k['escaped']}/{k['merged']}) | {pct(k['rejection_rate'])} "
            f"({k['rejected']}/{k['opened']}) | {pct(k['still_merged_7d'])} | {pct(k['valid_catch_rate'])} "
            f"({k['changes_verdicts']}) | {num(k['rounds_median'])}/{num(k['rounds_p90'])} | "
            f"{num(k['interventions_mean'] and round(k['interventions_mean'], 2))} "
            f"({k['interventions_count']}, {k['interventions_unknown_prs']}) | {k['tokens_per_merged_pr']} | "
            f"{pct(k['first_pass_rate'])} ({k['first_pass_prs']}) | {causes} |"
        )
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--repo", action="append", help="OWNER/NAME (repeat). Default: every repo in the verdict file")
    ap.add_argument("--verdicts", default=os.environ.get("FACTORY_VERDICTS", DEFAULT_VERDICTS))
    ap.add_argument("--clone-root", default=os.path.expanduser("~/Desktop/personal_coding"))
    args = ap.parse_args(argv)
    records = load_records(args.verdicts)
    repos = args.repo or sorted({repo for repo, _ in records})
    now = dt.datetime.now(dt.timezone.utc)
    rows = {}
    for repo in repos:
        prs, comments, log = rejections.fetch(repo, args.clone_root)
        review = fetch_review(repo)
        for p in prs:
            p.update(review.get(p["number"], {}))
        recs = [r for (rp, _), r in records.items() if rp == repo]
        rows[repo] = row(recs, prs, rejections.compute(prs, comments, log, now))
    rows["total"] = total(list(rows.values()))
    result = {repo: kpis(r) for repo, r in rows.items()}
    print(json.dumps(result, indent=2) if args.json else table(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
