#!/usr/bin/env python3
"""Review gate for one PR. Read-only. Exit 0 only when the PR may merge.

Usage:
  python3 agent-review-gate/scripts/gate.py <pr> [--repo OWNER/NAME] [--rules PATH]
      [--require-status CTX[,CTX]] [--roles-only] [--json]

Met when all three hold:
- every required role's latest verdict is PASS (triage.py decides the roles);
- every other check run on the head sha is success, neutral or skipped. The gate's own
  `review-gate` check and the `report` and `label` jobs are ignored;
- every --require-status context is `success` on the head sha.

--roles-only checks only the reviewer verdicts (and override). It skips the check runs and
the statuses, so the reusable workflow can post its verdict as a `review-gate` status.

Otherwise exit 1 and print one line per unmet condition. A role at the round cap
(ROUND_CAP verdicts, latest CHANGES) prints `round cap: orchestrator decides`.
Data comes from pr_report.py, so the parsing rules are the same as the sticky report.
"""

import argparse
import json
import os
import sys

import pr_report
import triage
from pr_report import IGNORED_CHECKS, check_key

PASSING = {"success", "neutral", "skipped"}
ROUND_CAP_TEXT = "round cap: orchestrator decides"


def latest_states(statuses):
    """Newest commit status per context -> state."""
    latest = {}
    for s in statuses:
        ctx = s.get("context", "")
        if ctx not in latest or s["id"] > latest[ctx]["id"]:
            latest[ctx] = s
    return {ctx: s.get("state", "") for ctx, s in latest.items()}


def level_rose(rules, before, after):
    """Pure: True when files pushed after a PASS triage higher than the files the PASS saw."""
    if not after:
        return False
    return triage.rank(triage.triage(after, rules)["level"]) > triage.rank(triage.triage(before, rules)["level"])


def mark_level_rise(summary, commits, commit_files, rules, base_merges=frozenset()):
    """A PASS-only role keeps its PASS across pushes unless a push after it raises the level (#78 item 2)."""
    for role in summary["roles"]:
        at = pr_report.parse_time(role.get("at"))
        if role["verdict"] != "PASS" or role["stale"] or not at:
            continue
        before, after = set(), set()
        for c in commits:
            if c.get("sha") in base_merges:  # update-branch merges bring base files, not PR changes
                continue
            when = pr_report.parse_time(((c.get("commit") or {}).get("committer") or {}).get("date"))
            (after if when and when > at else before).update(commit_files.get(c.get("sha"), ()))
        if level_rose(rules, sorted(before), sorted(after)):
            role["stale"] = True


def unmet(summary, statuses, require, roles_only=False):
    """Pure: return one line per unmet condition."""
    lines = []
    for row in summary["required"]:
        role = row["role"]
        rounds = (pr_report.find_role(summary["roles"], role) or {}).get("round", 0)
        if row["status"] == "PASS":
            if (pr_report.find_role(summary["roles"], role) or {}).get("stale"):
                lines.append(f"role {role}: PASS before last push (fix asked, or level rose)")
            continue
        if row["status"] == "missing":
            lines.append(f'role {role}: missing (post a comment line "{role}: PASS" or "{role}: CHANGES")')
        elif row["status"] == "CHANGES" and rounds >= pr_report.ROUND_CAP:
            lines.append(f"role {role}: {ROUND_CAP_TEXT}")
        else:
            lines.append(f"role {role}: {row['status']}")
    if roles_only:
        return lines
    for check in summary["checks"]:
        if check_key(check["name"]) in IGNORED_CHECKS:
            continue
        if check["state"] == "pending":
            lines.append(f"check {check['name']}: running")
        elif check["state"] not in PASSING:
            lines.append(f"check {check['name']}: {check['state']}")
    for ctx in require:
        if ctx not in statuses:
            lines.append(f"status {ctx}: missing")
        elif statuses[ctx] != "success":
            lines.append(f"status {ctx}: {statuses[ctx]}")
    return lines


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("pr", type=pr_report.validate_pr)
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY"), help="OWNER/NAME")
    ap.add_argument("--rules", default=None, help="rules file (default: REVIEW_RULES or .github/review-rules.toml)")
    ap.add_argument("--require-status", default="", help="comma list of commit status contexts that must be success")
    ap.add_argument("--roles-only", action="store_true", help="judge reviewer verdicts only (no checks, no statuses)")
    ap.add_argument("--json", action="store_true", help="print the result as JSON")
    args = ap.parse_args(argv)
    if not pr_report.REPO_RE.fullmatch(args.repo or ""):
        ap.error("pass --repo OWNER/NAME (GITHUB_REPOSITORY is not set)")
    rules_path = args.rules or pr_report.default_rules_path()
    if not os.path.isfile(rules_path):
        ap.error(f"rules file not found: {rules_path}")
    require = [s.strip() for s in args.require_status.split(",") if s.strip()]

    try:
        data = pr_report.fetch(args.repo, args.pr)
        head = data["meta"]["head"]["sha"]
        rules = triage.load_rules(rules_path)
        plan = triage.build_result(
            args.pr,
            data["meta"]["base"]["ref"],
            triage.changed_paths(data["files"]),
            rules,
            triage.changed_lines(data["files"]),
        )
        summary = pr_report.summarise(
            data["meta"],
            data["comments"],
            data["files"],
            data["commits"],
            data["checks"],
            plan,
            base_merges=data["base_merges"],
        )
        last = pr_report.last_push(data["commits"], data["base_merges"])
        if last and any(
            r["verdict"] == "PASS" and not r["stale"] and (pr_report.parse_time(r.get("at")) or last) < last
            for r in summary["roles"]
        ):
            commit_files = {
                c["sha"]: [
                    f["filename"]
                    for f in json.loads(pr_report.gh_api(f"repos/{args.repo}/commits/{c['sha']}")).get("files", [])
                ]
                for c in data["commits"]
                if c.get("sha")
            }
            mark_level_rise(summary, data["commits"], commit_files, rules, data["base_merges"])
        statuses = (
            {} if args.roles_only else latest_states(pr_report.gh_list(f"repos/{args.repo}/commits/{head}/statuses"))
        )
    except (pr_report.GhError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1

    lines = unmet(summary, statuses, require, args.roles_only)
    override = summary["override"]
    passed = override is not None or not lines
    notes = [f"ignored {i['kind']} from {i['login']} ({i['association']})" for i in summary["ignored"]]
    if args.json:
        print(
            json.dumps(
                {"pr": args.pr, "head": head, "pass": passed, "unmet": lines, "override": override, "ignored": notes},
                indent=2,
            )
        )
    else:
        out = notes + lines
        if override:
            out.append(f"override by {override['login']}: {override['reason']}")
        if passed:
            out.append(f"review gate: pass (PR #{args.pr} at {head[:7]})")
        print("\n".join(out))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
