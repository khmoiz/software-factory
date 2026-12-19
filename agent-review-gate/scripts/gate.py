#!/usr/bin/env python3
"""Review gate for one PR. Read-only. Exit 0 only when the PR may merge.

Usage:
  python3 agent-review-gate/scripts/gate.py <pr> [--repo OWNER/NAME] [--rules PATH]
      [--require-status CTX[,CTX]] [--roles-only] [--json]
  python3 agent-review-gate/scripts/gate.py --backfill OWNER/NAME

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

Each run appends one verdict record (JSON line) to FACTORY_VERDICTS, else
~/.local/state/software-factory/verdicts.jsonl. --backfill writes the same records for the
merged PRs of OWNER/NAME, read once from their comments, and prints the first-pass count.
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

import pr_report
import triage
from pr_report import IGNORED_CHECKS, check_key

# The Fixes-PR parse lives with the pr-body check, so gate.py reads it from there.
sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "features", "acceptance-checklist")
)
import pr_acceptance  # noqa: E402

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


def verdict_path():
    """FACTORY_VERDICTS (with ~ expanded), else the user state folder."""
    default = os.path.join("~", ".local", "state", "software-factory", "verdicts.jsonl")
    return os.path.expanduser(os.environ.get("FACTORY_VERDICTS") or default)


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def append_record(rec, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, sort_keys=True) + "\n")


def fixes_pr_of(body):
    """N of the PR body's one `Fixes-PR: #N` line, else None (no line, or more than one, or not a number)."""
    lines = [
        ln.strip() for ln in pr_acceptance.strip_comments(body or "").splitlines() if ln.strip().startswith("Fixes-PR:")
    ]
    match = pr_acceptance.FIXES.fullmatch(lines[0]) if len(lines) == 1 else None
    return int(match.group(1)) if match else None


def first_pass_of(comments):
    """Shared by the gate and the backfill. None when no non-bot comment has a PASS or CHANGES verdict line.

    Otherwise True when no such verdict line says CHANGES, else False.
    """
    verdicts = [v for v in (pr_report.verdict_line(c.get("body")) for c in comments if not pr_report.is_bot(c)) if v]
    if not verdicts:
        return None
    return not any(v == "CHANGES" for _, v in verdicts)


# (repo, PR) whose merge added the Fixes-PR line; PRs merged before it have no fix line
FIXES_PR_CUTOFF = ("khmoiz/software-factory", 125)
CAUSES = ("missed-item", "wrong-data", "failed-run", "security", "process", "scope", "test-gap", "other")
OLD_CAUSES = ("ui",)  # tags of old comments: backfill still records them, the gate no longer accepts them
CAUSE_RE = re.compile(r"^\s*Cause:\s*(\S+?)[.,;:!]*\s*$", re.MULTILINE)
MODEL_RE = re.compile(r"^\s*Model:\s*(\S.*?)[.,;:!]*\s*$", re.MULTILINE)


def verdict_facts(comments):
    """Shared by the gate and the backfill: (first_reject_cause, model_served).

    The cause is the `Cause: <tag>` line of the first non-bot CHANGES comment; a missing or unknown tag is `other`.
    None when no CHANGES comment exists. model_served maps each role to the `Model: <name>` footer of its latest
    verdict comment, None when that comment has no footer.
    """
    cause, models = None, {}
    for c in comments:
        if pr_report.is_bot(c):
            continue
        body = c.get("body") or ""
        found = pr_report.verdict_line(body)
        if not found:
            continue
        role, verdict = found
        if verdict == "CHANGES" and cause is None:
            tag = CAUSE_RE.search(body)
            cause = tag.group(1) if tag and tag.group(1) in CAUSES + OLD_CAUSES else "other"
        model = MODEL_RE.search(body)
        models[role] = model.group(1) if model else None
    return cause, models


def no_cause_roles(comments):
    """Roles whose latest non-bot verdict is CHANGES with no valid `Cause:` line. The gate counts them as not answered."""
    latest = {}
    for c in comments:
        trusted = pr_report.trusted(c) and not pr_report.is_bot(c)
        found = pr_report.verdict_line(c.get("body")) if trusted else None
        if found:
            tag = CAUSE_RE.search(c.get("body") or "")
            latest[found[0]] = found[1] == "CHANGES" and not (tag and tag.group(1) in CAUSES)
    return frozenset(role for role, bad in latest.items() if bad)


def pr_diff(repo, base, head):
    """The PR's own change: diff from the merge base to head, as text."""
    accept = "Accept: application/vnd.github.diff"
    proc = subprocess.run(
        ["gh", "api", "-H", accept, f"repos/{repo}/compare/{base}...{head}"], capture_output=True, text=True
    )
    if proc.returncode:
        raise pr_report.GhError(f"gh api compare failed: {proc.stderr.strip()}")
    return proc.stdout


def patch_key(diff):
    """sha256 of the PR diff's content, minus the index, hunk and context lines that a base merge moves.
    A binary file keeps its index line: that line is the only name of the new content."""
    kept = []
    for section in re.split(r"(?m)^(?=diff --git )", diff):
        binary = "GIT binary patch" in section or "Binary files " in section
        for ln in section.split("\n"):
            if ln.startswith("index ") and not binary or ln.startswith(("@@ ", " ")):
                continue
            kept.append(ln)
    return hashlib.sha256("\n".join(kept).encode("utf-8")).hexdigest()


def patch_of(repo, base, head):
    """patch_key of the PR's diff. None when the diff cannot be fetched."""
    try:
        return patch_key(pr_diff(repo, base, head))
    except (pr_report.GhError, OSError):
        return None


def base_merge_keep(summary, commits, patch, key_at):
    """Clear the stale flag of PASS roles whose comment names the head it reviewed (`Head: <sha>`), when that sha
    is a PR commit, every commit after it is a merge, the PR diff key at it (key_at(sha), fetched live) is the same
    as now, and every check is green. No Head line or an unknown sha: no keep. Returns [(role, head sha)], else []."""
    if not patch or not summary["checks"] or any(c["state"] not in PASSING for c in summary["checks"]):
        return []
    shas = [c.get("sha") for c in commits or []]
    kept = []
    for role in summary["roles"]:
        sha = role.get("head")
        if not (role["stale"] and role["verdict"] == "PASS" and sha in shas):
            continue
        later = commits[shas.index(sha) + 1 :]
        if not later or any(len(c.get("parents") or []) != 2 for c in later):
            continue
        if key_at(sha) == patch:
            role["stale"] = False
            kept.append((role["role"], sha))
    return kept


def record_verdicts(repo, pr, head, summary, comments, patch=None, fixes_pr=None):
    """Append one verdict record. A failed write prints one warning on stderr and never fails the gate."""
    cause, models = verdict_facts(comments)
    rec = {
        "repo": repo,
        "pr": pr,
        "head": head,
        "round": {r["role"]: r.get("round", 0) for r in summary["roles"]},
        "roles": {row["role"]: row["status"] for row in summary["required"]},
        "first_pass": first_pass_of(comments),
        "first_reject_cause": cause,
        "model_served": models,
        "patch_id": patch,
        "fixes_pr": fixes_pr,
        "interventions": pr_report.count_interventions(comments)[0],
        "time": utc_now(),
    }
    try:
        append_record(rec, verdict_path())
    except OSError as exc:
        print(f"warning: verdict record not written: {exc}", file=sys.stderr)


def write_records(path, recs):
    """Replace the verdict file atomically: temp file in the same folder, then rename."""
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".verdicts-", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        for rec in recs:
            fh.write(json.dumps(rec, sort_keys=True) + "\n")
    os.replace(tmp, path)


def backfill(repo, limit=None):
    """One record per merged PR, from its comments (one read). Prints the first-pass count.

    limit N: only the newest N merged PRs (by merge time).
    """
    path = verdict_path()
    existing = []
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            existing = [json.loads(ln) for ln in fh.read().splitlines() if ln.strip()]
    index = {(r["repo"], r["pr"], r["head"]): i for i, r in enumerate(existing)}
    changed = False
    merged = [p for p in pr_report.gh_list(f"repos/{repo}/pulls?state=closed") if p.get("merged_at")]
    merged.sort(key=lambda p: p["merged_at"], reverse=True)
    merged = merged[:limit] if limit else merged
    # shortcut: the cutoff is software-factory PR #125's merge time for every repo; if the lookup fails, fixes_pr is left unknown (absent)
    since = None
    try:
        since = json.loads(pr_report.gh_api(f"repos/{FIXES_PR_CUTOFF[0]}/pulls/{FIXES_PR_CUTOFF[1]}"))["merged_at"]
    except (pr_report.GhError, ValueError, KeyError, TypeError) as exc:
        print(f"warning: fixes_pr cutoff not read, fixes_pr left unset: {exc}", file=sys.stderr)
    first_v = reviewed = 0
    for p in merged:
        comments = pr_report.gh_list(f"repos/{repo}/issues/{p['number']}/comments")
        latest, count = {}, {}
        for c in comments:
            if pr_report.is_bot(c):
                continue
            found = pr_report.verdict_line(c.get("body"))
            if found:
                role, verdict = found
                latest[role] = verdict
                count[role] = count.get(role, 0) + 1
        fp = first_pass_of(comments)
        if fp is not None:  # None: the PR has no verdict line at all
            reviewed += 1
            first_v += fp
        cause, models = verdict_facts(comments)
        head = p["head"]["sha"]
        rec = {
            "repo": repo,
            "pr": p["number"],
            "head": head,
            "round": count,
            "roles": latest,
            "first_pass": fp,
            "first_reject_cause": cause,
            "model_served": models,
            "time": p["merged_at"],
        }
        if since and p["merged_at"] >= since:  # a field absent means unknown, null means no escaped defect
            rec["fixes_pr"] = fixes_pr_of(p.get("body"))
        key = (repo, p["number"], head)
        if key not in index:
            existing.append(rec)
            index[key] = len(existing) - 1
            changed = True
        elif not {"first_pass", "first_reject_cause", "model_served"} <= existing[index[key]].keys() or (
            since is not None and ("fixes_pr" in existing[index[key]]) != ("fixes_pr" in rec)
        ):
            # a record from before these fields, or one with a null fixes_pr that now must be absent: replace it
            existing[index[key]] = rec
            changed = True
    if changed:
        write_records(path, existing)
    print(
        f"first pass: {first_v} of {reviewed} merged PRs with a verdict "
        f"({len(merged) - reviewed} with no verdict, {len(merged)} merged)"
    )
    return 0


def unmet(summary, statuses, require, roles_only=False, no_cause=frozenset()):
    """Pure: return one line per unmet condition. no_cause: roles from no_cause_roles()."""
    lines = []
    for row in summary["required"]:
        role = row["role"]
        rounds = (pr_report.find_role(summary["roles"], role) or {}).get("round", 0)
        if row["status"] == "CHANGES" and role.lower() in no_cause:
            lines.append(
                f'role {role}: missing (a CHANGES verdict needs a line "Cause: <tag>", tag one of: {", ".join(CAUSES)})'
            )
            continue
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


SUBJECT_TICKET_RE = re.compile(r"\(#(\d+)\)")
LOCK_FILES = ("*.lock", "package-lock.json", "go.sum")


def size_unmet(data, rules):
    """Pure: one line per size limit the PR breaks. Limits come from the rules file `[size]` table."""
    size = (rules or {}).get("size", {})
    max_lines, max_commits = size.get("code_lines", 3500), size.get("commits", 30)
    content = [triage.glob_re(g) for g in size.get("content", [])]
    lock = [triage.glob_re(g) for g in LOCK_FILES]

    def is_content(f):
        return any(rx.fullmatch(f["filename"]) for rx in content)

    def is_lock(f):
        return any(rx.fullmatch(f["filename"].rsplit("/", 1)[-1]) for rx in lock)

    code = [f for f in data["files"] if not is_content(f) and not is_lock(f)]
    lines = []
    changed = sum(f.get("additions", 0) + f.get("deletions", 0) for f in code)
    if changed > max_lines:
        lines.append(f"size: {changed} changed lines of code, limit {max_lines}: split the ticket into smaller PRs")
    commits = data["commits"]
    if len(commits) > max_commits:
        lines.append(f"size: {len(commits)} commits, limit {max_commits}: squash the commits or split the ticket")
    merges = [c for c in commits if len(c.get("parents") or []) > 1 and c.get("sha") not in data["base_merges"]]
    if merges:
        lines.append(f"size: {len(merges)} merge commit(s) of another branch: rebase onto the base, drop the merge")
    tickets = set(pr_report.ticket_numbers((data["meta"] or {}).get("body")))
    for c in commits:
        subject = ((c.get("commit") or {}).get("message") or "").split("\n", 1)[0]
        tickets.update(int(n) for n in SUBJECT_TICKET_RE.findall(subject))
    if len(tickets) > 1:
        names = ", ".join(f"#{n}" for n in sorted(tickets))
        lines.append(f"size: {len(tickets)} tickets ({names}), limit 1: split the PR, one ticket each")
    if content and code and any(is_content(f) for f in data["files"]):
        lines.append(
            "size: the PR changes both code and content, limit one kind: split it into a code PR and a content PR"
        )
    return lines


MISSING_RE = re.compile(r"role (.+): missing \(")


def status_desc(lines):
    """Pure: the review-gate status text (at most 140 chars). Names every missing role when two or more are missing."""
    missing = [m.group(1) for m in map(MISSING_RE.match, lines) if m]
    if len(missing) < 2:
        desc = lines[0] if lines else "review gate failed"
        return desc if len(lines) < 2 else f"{desc} (+{len(lines) - 1} more in the job log)"
    extra = len(lines) - len(missing)
    desc = ""
    for k in range(len(missing), 0, -1):
        names = ", ".join(missing[:k])
        more = f" +{len(missing) - k}" if k < len(missing) else ""
        tail = f" +{extra} more in the job log" if extra else ""
        desc = f'missing: {names}{more} (post "<role>: PASS"){tail}'
        if len(desc) <= 140:
            break
    return desc


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--status-desc", metavar="JSON", help="print the review-gate status text for a --json result file")
    ap.add_argument("pr", nargs="?", type=pr_report.validate_pr)
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY"), help="OWNER/NAME")
    ap.add_argument("--rules", default=None, help="rules file (default: REVIEW_RULES or .github/review-rules.toml)")
    ap.add_argument("--require-status", default="", help="comma list of commit status contexts that must be success")
    ap.add_argument("--roles-only", action="store_true", help="judge reviewer verdicts only (no checks, no statuses)")
    ap.add_argument("--json", action="store_true", help="print the result as JSON")
    ap.add_argument("--backfill", metavar="OWNER/NAME", help="write verdict records for merged PRs (reads GitHub)")
    ap.add_argument("--limit", type=int, metavar="N", help="with --backfill: only the newest N merged PRs")
    args = ap.parse_args(argv)
    if args.status_desc:
        with open(args.status_desc, encoding="utf-8") as fh:
            print(status_desc(json.load(fh)["unmet"]))
        return 0
    if args.backfill:
        if not pr_report.REPO_RE.fullmatch(args.backfill):
            ap.error("--backfill takes OWNER/NAME")
        if args.limit is not None and args.limit < 1:
            ap.error("--limit takes N >= 1")
        try:
            return backfill(args.backfill, args.limit)
        except (pr_report.GhError, ValueError) as exc:
            print(str(exc), file=sys.stderr)
            return 1
    if args.pr is None:
        ap.error("pass a PR number, or --backfill OWNER/NAME")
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
        patch = patch_of(args.repo, data["meta"]["base"]["ref"], head)
        keys = {}
        key_at = lambda sha: keys.setdefault(sha, patch_of(args.repo, data["meta"]["base"]["ref"], sha))  # noqa: E731
        kept = base_merge_keep(summary, data["commits"], patch, key_at)
    except (pr_report.GhError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1

    lines = unmet(summary, statuses, require, args.roles_only, no_cause_roles(data["comments"]))
    size = size_unmet(data, rules)
    override = summary["override"]
    passed = (override is not None or not lines) and not size
    lines += size
    record_verdicts(args.repo, args.pr, head, summary, data["comments"], patch, fixes_pr_of(data["meta"].get("body")))
    notes = [f"ignored {i['kind']} from {i['login']} ({i['association']})" for i in summary["ignored"]]
    notes += [f"kept PASS {role}: PR #{args.pr} {at} -> {head} patch-id {patch}" for role, at in kept]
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
