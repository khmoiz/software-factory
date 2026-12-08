#!/usr/bin/env python3
"""PR rejection rate per repo: closed without merge, superseded, reverted; plus fix-after-merge and 7-day survival.

Usage:
  rejections.py OWNER/REPO... [--json] [--since DAYS] [--clone-root DIR]

Data: `gh pr list` and `gh api` for PRs and close comments; `git log main` in DIR/<repo name>.
Unknown close reasons stay `unknown`. Each PR counts once, in one kind.
Rate = (closed + superseded + reverted) / opened PRs. Survival = merged PRs older than 7 days still merged / merged PRs older than 7 days.
"""

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys

REVERT_SHA = re.compile(r"This reverts commit ([0-9a-f]{7,40})")
SUPERSEDES = re.compile(r"^Supersedes: #(\d+) Reason: (conflict|stale|scope|other)$", re.M)
FIXES = re.compile(r"^Fixes-PR: #(\d+)$", re.M)
CLOSE_REASON = re.compile(r"^Closed: (.+)$", re.M)
SQUASH_REVERT = re.compile(r'^Revert ".*\(#(\d+)\)"')
TRUSTED = {"OWNER", "MEMBER", "COLLABORATOR"}
KINDS = ("closed", "superseded", "reverted")


def parse_log(text):
    """Git log records (`%H<US>%s<US>%b<RS>`) -> list of (sha, subject, body)."""
    out = []
    for rec in text.split("\x1e"):
        parts = rec.strip("\n").split("\x1f")
        if len(parts) == 3 and parts[0]:
            out.append((parts[0], parts[1], parts[2]))
    return out


def reverted_shas(log):
    """Map each reverted commit sha to the revert commit's sha. Needs the body sha or a `Revert` subject."""
    found = {}
    for sha, subject, body in log:
        match = REVERT_SHA.search(body) or (REVERT_SHA.search(subject) if subject.startswith("Revert") else None)
        if match:
            found[match.group(1)] = sha
    return found


def compute(prs, comments, log, now, since_days=None):
    """prs: gh pr list dicts. comments: number -> list of gh comment dicts. log: parse_log output."""
    by_num = {p["number"]: p for p in prs}
    cutoff = now - dt.timedelta(days=since_days) if since_days else None
    opened = [p for p in prs if cutoff is None or _ts(p["createdAt"]) >= cutoff]
    opened_nums = {p["number"] for p in opened}

    def pr_of_sha(sha):
        for p in prs:
            oid = (p.get("mergeCommit") or {}).get("oid") or ""
            if oid and (oid.startswith(sha) or sha.startswith(oid)):
                return p["number"]
        return None

    reverted = {}
    for target in reverted_shas(log):
        num = pr_of_sha(target)
        if num is not None:
            reverted[num] = True
    for _sha, subject, _body in log:
        match = SQUASH_REVERT.match(subject)
        if match and int(match.group(1)) in by_num:
            reverted[int(match.group(1))] = True

    superseded = {}
    for p in prs:
        if p.get("authorAssociation") not in TRUSTED:
            continue
        for num, reason in SUPERSEDES.findall(p.get("body") or ""):
            superseded.setdefault(int(num), reason)

    fixed = set()
    for p in opened:
        for num in FIXES.findall(p.get("body") or ""):
            fixed.add(int(num))

    kind_of, reason_of = {}, {}
    for p in opened:
        num = p["number"]
        if p.get("mergedAt"):
            if num in reverted:
                kind_of[num] = "reverted"
            continue
        if p.get("state") != "CLOSED":
            continue
        if num in superseded:
            kind_of[num], reason_of[num] = "superseded", superseded[num]
        else:
            kind_of[num] = "closed"
            reason_of[num] = _close_reason(comments.get(num, []))

    counts = {k: 0 for k in KINDS}
    reasons = {}
    for num, kind in kind_of.items():
        counts[kind] += 1
        if kind in ("closed", "superseded"):
            key = f"{kind}:{reason_of[num]}"
            reasons[key] = reasons.get(key, 0) + 1
    rejected = sum(counts.values())
    rate = rejected / len(opened) if opened else None

    merged_old = [p for p in prs if p.get("mergedAt") and _ts(p["mergedAt"]) <= now - dt.timedelta(days=7)]
    still = [p for p in merged_old if p["number"] not in reverted]
    survival = len(still) / len(merged_old) if merged_old else None

    return {
        "opened": len(opened),
        "counts": counts,
        "reasons": reasons,
        "rejected": rejected,
        "rejection_rate": rate,
        "fix_after_merge": len([n for n in fixed if n in by_num]),
        "merged_older_7d": len(merged_old),
        "still_merged_7d": len(still),
        "survival_7d": survival,
        "opened_numbers": sorted(opened_nums),
    }


def _close_reason(comments):
    for c in comments:
        if c.get("author_association") in TRUSTED:
            match = CLOSE_REASON.search(c.get("body") or "")
            if match:
                return match.group(1).strip()
    return "unknown"


def _ts(text):
    return dt.datetime.fromisoformat(text.replace("Z", "+00:00"))


def _run(args, cwd=None):
    res = subprocess.run(args, capture_output=True, text=True, cwd=cwd)
    if res.returncode != 0:
        raise SystemExit(f"{' '.join(args)} failed: {res.stderr.strip()}")
    return res.stdout


def fetch(repo, clone_root):
    prs = json.loads(
        _run(
            [
                "gh",
                "pr",
                "list",
                "--repo",
                repo,
                "--state",
                "all",
                "--limit",
                "1000",
                "--json",
                "number,title,state,body,mergedAt,createdAt,mergeCommit",
            ]
        )
    )
    assoc_out = _run(
        [
            "gh",
            "api",
            f"repos/{repo}/pulls?state=all&per_page=100",
            "--paginate",
            "--jq",
            ".[] | [.number, .author_association] | @tsv",
        ]
    )
    assoc = {int(n): a for n, a in (line.split("\t") for line in assoc_out.splitlines() if line)}
    for p in prs:
        p["authorAssociation"] = assoc.get(p["number"])
    comments = {}
    for p in prs:
        if p["state"] == "CLOSED" and not p.get("mergedAt"):
            comments[p["number"]] = json.loads(
                _run(["gh", "api", f"repos/{repo}/issues/{p['number']}/comments", "--paginate"]) or "[]"
            )
    fmt = "%H%x1f%s%x1f%b%x1e"
    log = parse_log(_run(["git", "log", "main", f"--format={fmt}"], cwd=os.path.join(clone_root, repo.split("/")[1])))
    return prs, comments, log


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("repos", nargs="+", help="OWNER/REPO")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--since", type=int, default=None, help="only PRs opened in the last DAYS days")
    ap.add_argument("--clone-root", default=os.path.expanduser("~/Desktop/personal_coding"))
    args = ap.parse_args(argv)
    now = dt.datetime.now(dt.timezone.utc)
    result = {}
    for repo in args.repos:
        prs, comments, log = fetch(repo, args.clone_root)
        result[repo] = compute(prs, comments, log, now, args.since)
    if args.json:
        print(json.dumps(result, indent=2))
        return 0
    for repo, r in result.items():
        rate = "n/a" if r["rejection_rate"] is None else f"{r['rejection_rate']:.1%}"
        surv = "n/a" if r["survival_7d"] is None else f"{r['survival_7d']:.1%}"
        print(f"{repo}: opened {r['opened']}, rejected {r['rejected']}, rejection rate {rate}")
        for kind in KINDS:
            print(f"  {kind}: {r['counts'][kind]}")
        for key, n in sorted(r["reasons"].items()):
            print(f"    {key}: {n}")
        print(f"  fix-after-merge: {r['fix_after_merge']}")
        print(f"  still merged after 7 days: {r['still_merged_7d']} of {r['merged_older_7d']} ({surv})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
