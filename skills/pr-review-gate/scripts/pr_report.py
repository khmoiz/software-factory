#!/usr/bin/env python3
"""PR status report: one sticky comment built only from data already on the PR.

Usage:
  python3 agent-review-gate/scripts/pr_report.py <pr> [--post] [--repo OWNER/NAME] [--rules PATH]

--repo defaults to GITHUB_REPOSITORY. --rules defaults to env REVIEW_RULES, else
.github/review-rules.toml in the current directory (the calling repo).

Prints the Markdown report. With --post, creates or edits the sticky comment
(marker line below). Python stdlib only; reads and writes through `gh api`,
called with an argv list (no shell).

Parsing rules (heuristics, documented so reviewers can check them):
- A reviewer verdict is a comment whose first non-empty line is
  `<Role>: PASS` or `<Role>: CHANGES`. Bot comments and any comment that
  contains the marker are not parsed.
- Only comments whose `author_association` is OWNER, MEMBER or COLLABORATOR count.
  Other verdicts and overrides are listed as `ignored` and never counted.
- `Blocker:` lines of a CHANGES verdict are blockers, numbered 1..n in order.
  The old short label `B:` is accepted too. `Follow-up:` (or `F:`) lines are notes and
  `Not checked:` (or `X:`) lines are gaps. Each label can carry a number: `B2:` is blocker 2.
  Labels are case-sensitive: `blocker:` or `Follow up:` is prose, not a label.
- Clearing a blocker. A worker line counts only if it contains `fixed in <sha>`.
  Only a CHANGES verdict posted BEFORE that line can be cleared by it.
  (1) Numbered clear: `Blocker <i> fixed in <sha>` (or `Blocker<i>`, `B<i>`)
  clears blocker i of the newest CHANGES verdict before the line, from any role.
  (2) Role-named clear: `<Role> blocker <i> fixed in <sha>` clears blocker i of
  that role's newest CHANGES verdict before the line. Role match is exact and
  case-insensitive; the name is the one the verdict uses (`Ticket alignment`).
  (3) File clear: a line that names the blocker's `file:line` as a whole token
  (`src/a.rs:1` does not match `src/a.rs:10`) clears that blocker.
  A later PASS from the same role clears all of its blockers.
- Round = number of verdicts by one role; the cap is ROUND_CAP.
- Required roles and the level come from triage.py for the PR's files. A required
  role with no verdict is `missing`, and the status stays `Waiting on review`.
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone

MARKER = "<!-- pr-report -->"
ROUND_CAP = 3
GITHUB_BODY_LIMIT = 65000

PR_NUMBER_RE = re.compile(r"[0-9]{1,9}")
REPO_RE = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
VERDICT_RE = re.compile(r"^\s*([A-Za-z][A-Za-z /&-]{0,40}?)\s*:\s*(PASS|CHANGES)[\s.,;!:\u2013\u2014-]*$")
TAG_LINE_RE = r"^\s*(?:{tags})\s?(\d*):\s*(.*\S)\s*$"
SHORT_LABELS = {"B": "Blocker", "F": "Follow-up", "X": "Not checked"}
# `B2:` at the start, or `B2` after an optional role name in a fix line.
SHORT_LABEL_RE = re.compile(r"^(?:([BFX])(\d*)(?=:)|((?:[A-Za-z][A-Za-z /&-]*? (?=B\d+\b.*fixed in))?)B(\d+)\b)")
FIXED_RE = re.compile(r"fixed in\s+([0-9a-f]{7,40})", re.IGNORECASE)
# Worker clear line: optional role name, then `Blocker <n>` or `B<n>`. Group 1 is the role, group 2 the number.
BLOCKER_TAG_RE = re.compile(r"^\s*(?:([A-Za-z][A-Za-z /&-]*?)\s+)?(?:Blocker|B)\s*(\d+)\b", re.IGNORECASE)
LOCATION_RE = re.compile(r"[\w./-]+\.\w+:\d+")
OVERRIDE_RE = re.compile(r"^\s*Orchestrator: gate override\s+(.*\S)\s*$")
INTERVENTION_KINDS = ("fix", "override", "rereview", "body-edit", "hand-merge", "rebase", "close", "other")
INTERVENTION_RE = re.compile(r"^\s*Orchestrator: intervention\s+([a-z-]+):\s*(.*\S)\s*$")
HEAD_RE = re.compile(r"^\s*Head:\s*([0-9a-f]{40})\b")  # the head the reviewer names (#116 item 15)


def head_line(lines):
    """Sha of a `Head:` line, read only from the second non-empty line (the first is the verdict), else None."""
    filled = [ln for ln in lines if ln.strip()]
    m = HEAD_RE.match(filled[1]) if len(filled) > 1 else None
    return m.group(1) if m else None


FAILED_CONCLUSIONS = {"failure", "cancelled", "timed_out", "action_required", "startup_failure"}
TRUSTED_ASSOCIATIONS = {"OWNER", "MEMBER", "COLLABORATOR"}
TICKET_RE = re.compile(r"(?i)(?:closes|fixes|resolves|refs)\s+#(\d+)")
# Checks that never count as CI: the gate itself and the report and label jobs.
IGNORED_CHECKS = {"review-gate", "report", "label"}
# Defaults for review-rules.toml: `[areas]` (ordered, first match wins) and `levels.<L>.name`.
DEFAULT_AREAS = {
    "CI and automation": r"^\.github/workflows/",
    "Repo settings": r"^\.github/",
    "Toolchain and deps": r"(^|/)(Cargo\.(toml|lock)|deny\.toml|mise\.toml|rust-toolchain\.toml|pyproject\.toml)$",
    "Product code": r"^src/",
    "Tests": r"^tests/|_test\.|/tests/",
    "Docs": r"\.md$|^docs/",
    "Other": r".",
}
CONVENTIONAL_RE = re.compile(
    r"^(feat|fix|docs|style|refactor|perf|test|build|ci|chore|revert)" r"(\([^()\r\n]+\))?!?: \S"
)

DEFAULT_LEVEL_MEANS = {
    "S0": "docs only",
    "S1": "tests or config",
    "S2": "product code",
    "S3": "data or format",
    "S4": "runs commands or CI",
}


class GhError(RuntimeError):
    pass


# ---------- GitHub access (argv list, no shell) ----------


def gh_api(path, method=None, body=None):
    argv = ["gh", "api", "-H", "Accept: application/vnd.github+json"]
    if method:
        argv += ["--method", method]
    if body is not None:
        argv += ["--input", "-"]
    argv.append(path)
    proc = subprocess.run(
        argv,
        input=json.dumps(body) if body is not None else None,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise GhError(f"gh api {path} failed: {proc.stderr.strip()}")
    return proc.stdout


def gh_list(path, key=None):
    """Read every page of a list endpoint (100 per page)."""
    items = []
    page = 1
    sep = "&" if "?" in path else "?"
    while True:
        data = json.loads(gh_api(f"{path}{sep}per_page=100&page={page}"))
        chunk = data.get(key, []) if key else data
        items.extend(chunk)
        if len(chunk) < 100:
            return items
        page += 1


def commit_statuses(base, sha):
    """Newest status of each context on a commit (`local/checks`). [] when the token cannot read statuses."""
    try:
        return gh_list(f"{base}/commits/{sha}/status", key="statuses")
    except GhError as exc:
        print(f"warning: commit statuses left out: {exc}", file=sys.stderr)
        return []


def fetch(repo, pr):
    base = f"repos/{repo}"
    meta = json.loads(gh_api(f"{base}/pulls/{pr}"))
    titles = {}  # ticket number -> title; None when the lookup fails (the report shows the number only)
    for n in ticket_numbers(meta.get("body")):
        try:
            titles[n] = json.loads(gh_api(f"{base}/issues/{n}"))["title"]
        except (GhError, KeyError, ValueError):
            titles[n] = None
    files = gh_list(f"{base}/pulls/{pr}/files")
    commits = gh_list(f"{base}/pulls/{pr}/commits")
    return {
        "meta": meta,
        "comments": gh_list(f"{base}/issues/{pr}/comments"),
        "files": files,
        "commits": commits,
        "base_merges": base_merge_shas(repo, commits, files),
        "checks": gh_list(f"{base}/commits/{meta['head']['sha']}/check-runs", key="check_runs"),
        "statuses": commit_statuses(base, meta["head"]["sha"]),
        "titles": titles,
    }


# ---------- parsing (pure, tested) ----------


def ticket_numbers(body):
    """Issue numbers a PR body closes, fixes, resolves or refs, in order, no repeats."""
    return list(dict.fromkeys(int(n) for n in TICKET_RE.findall(body or "")))


def check_key(name):
    """Caller jobs show as `caller / job`. The job name is the last part."""
    return name.rsplit(" / ", 1)[-1]


def area_table(rules=None):
    """Ordered (name, regex) pairs from review-rules.toml `[areas]`, else the defaults."""
    return list((rules or {}).get("areas", DEFAULT_AREAS).items())


def level_meaning(rules, level):
    """`levels.<L>.means` from review-rules.toml, else the default meaning, else the level name."""
    # Rule names are short codes (`exec`); a reader needs the meaning, so `means` and the defaults win.
    spec = rules["levels"][level]
    return spec.get("means") or DEFAULT_LEVEL_MEANS.get(level) or spec.get("name", "")


def is_bot(comment):
    user = comment.get("user") or {}
    return user.get("type") == "Bot" or user.get("login", "").endswith("[bot]")


def trusted(comment):
    return comment.get("author_association") in TRUSTED_ASSOCIATIONS


def parse_time(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")) if text else None


def base_merge_shas(repo, commits, files):
    """Shas of merges that leave the PR diff against the base unchanged: the merge changes no file of that
    diff against its first (PR-side) parent. This covers a merge of the base branch and, in a stacked PR,
    a merge of the old head of a branch the base got as a squash merge. These are not code pushes. A merge
    that brings in code the base lacks, or changes a PR file (conflict fix, hand edit), is a code push."""
    pr_files = {f["filename"] for f in files}
    found = set()
    for c in commits or []:
        parents = c.get("parents") or []
        if len(parents) == 2:
            compared = json.loads(gh_api(f"repos/{repo}/compare/{parents[0]['sha']}...{c['sha']}"))
            if not {f["filename"] for f in compared.get("files", [])} & pr_files:
                found.add(c["sha"])
    return found


def last_push(commits, base_merges=frozenset()):
    """Committer date of the newest commit that is not a base-merge, or None."""
    pushes = [c for c in commits or [] if c.get("sha") not in base_merges]
    if not pushes:
        return None
    return parse_time(((pushes[-1].get("commit") or {}).get("committer") or {}).get("date"))


# Reviewer comments use the display name from the reviewer brief; rules use the short role key.
# shortcut: fixed alias table, move it into review-rules.toml when a repo needs its own names.
ROLE_ALIASES = {"alignment": ("ticket alignment",)}


def find_role(roles, name):
    """Exact, case-insensitive role match (`Not Security` is not `Security`), plus the known aliases."""
    names = {name.casefold(), *ROLE_ALIASES.get(name.casefold(), ())}
    return next((r for r in roles if r["role"].casefold() in names), None)


def verdict_line(body):
    """(role, PASS|CHANGES) from the first non-empty line of a comment body, else None.

    The one verdict parser: pr_report.summarise and gate.py both use it.
    """
    first = next((ln for ln in (body or "").splitlines() if ln.strip()), "")
    m = VERDICT_RE.match(first)
    return (m.group(1).strip().lower(), m.group(2)) if m else None


def numbered(lines, *tags):
    """(number, text) of every line that starts with one of `tags` (`Blocker:`, `B2:`, ...). Case-sensitive.

    The number is the one on the label, else the position of the line among them."""
    alts = "|".join(re.escape(t) for t in tags)
    found = [m for m in map(re.compile(TAG_LINE_RE.format(tags=alts)).match, lines) if m]
    return [(int(m.group(1) or i), m.group(2).strip()) for i, m in enumerate(found, 1)]


def tagged(lines, *tags):
    return [text for _, text in numbered(lines, *tags)]


def expand_label(line):
    """`B2: text` reads `Blocker 2: text`. The source comment keeps its own words."""

    def full(m):
        if not m.group(1):
            return f"{m.group(3)}Blocker {m.group(4)}"
        return SHORT_LABELS[m.group(1)] + (f" {m.group(2)}" if m.group(2) else "")

    return SHORT_LABEL_RE.sub(full, line)


def quote(text):
    """Neutralise user text: no mentions, no marker or HTML, no table breaks, no fake links or images."""
    text = text.replace("\\", "\\\\").replace("&", "&amp;")  # first: both can undo the escapes below
    text = text.replace("`", "'").replace("@", "@\u200b")
    text = text.replace("<", "&lt;").replace(">", "&gt;").replace("|", "\\|")
    return text.replace("[", "\\[").replace("]", "\\]").replace("!", "\\!")


def code(text):
    """User text as a code span. Markdown stays inert in it, and only a backtick or a blank line can end it."""
    return "`" + re.sub(r"\s", " ", text).replace("`", "'") + "`"


def whole_location(loc, text):
    """True when `loc` (`src/a.rs:1`) appears in `text` as a whole token: `src/a.rs:10` does not match."""
    return re.search(r"(?<![\w./-])" + re.escape(loc) + r"(?![\w]|[./-]\w)", text) is not None


def clears(n, loc, verdict, changes, fix_idx, line):
    """True when worker line `line` (at comment index `fix_idx`) clears blocker `n` (text `loc`) of `verdict`."""
    if loc and whole_location(loc, line):
        return True
    tag = BLOCKER_TAG_RE.match(line)
    if not tag or int(tag.group(2)) != n:
        return False
    named = tag.group(1)
    before = [c for c in changes if c["index"] < fix_idx and (not named or c["role"].casefold() == named.casefold())]
    # The newest CHANGES verdict before the line is the target: any role when unnamed, the named role otherwise.
    target = max(before, key=lambda c: c["index"], default=None)
    return target is verdict


def reported_fix(n, text, verdict, changes, fixes):
    """First later (comment index, line) that clears blocker `n` of one CHANGES verdict, else None.

    `changes`: every CHANGES verdict dict. `fixes`: (comment index, line) for each worker line with `fixed in`.
    """
    loc = LOCATION_RE.search(text)
    loc = loc.group(0) if loc else None
    later = (f for f in fixes if f[0] > verdict["index"])
    return next((f for f in later if clears(n, loc, verdict, changes, *f)), None)


def open_blockers(verdict, changes, fixes):
    """Blockers of one CHANGES verdict that no later fix line clears."""
    return [text for n, text in verdict["blockers"] if not reported_fix(n, text, verdict, changes, fixes)]


def blocker_log(changes, verdicts, fixes, kept, commits):
    """Every blocker ever raised, with its reported fix and the next PASS of the same role.

    A reported fix is the worker's word. Only a PASS that comes after it, on a head that holds it, is a reviewer's."""

    def position(sha):
        return next((i for i, c in enumerate(commits) if sha and c["sha"].startswith(sha.lower())), None)

    def confirms(v, after, fixed_at):
        seen = position(v["head"])
        too_old = None not in (seen, fixed_at) and seen < fixed_at
        return v["verdict"] == "PASS" and v["index"] > after and not too_old

    log = []
    for verdict in changes:
        history = verdicts[verdict["role"]]
        for n, text in verdict["blockers"]:
            fix = reported_fix(n, text, verdict, changes, fixes)
            sha = FIXED_RE.search(fix[1]).group(1) if fix else None
            after = fix[0] if fix else verdict["index"]
            passed = next((v for v in history if confirms(v, after, position(sha))), None)
            log.append(
                {
                    "role": verdict["role"],
                    "round": history.index(verdict) + 1,
                    "number": n,
                    "text": text,
                    "link": verdict["link"],
                    "fix": {"sha": sha, "link": kept[fix[0]].get("html_url", "")} if fix else None,
                    "passed": passed["link"] if passed else None,
                    "latest": verdict is history[-1],
                }
            )
    return log


def required_rows(plan, roles):
    """One row per required role: the model, and PASS / CHANGES / missing from its latest verdict."""
    rows = []
    for role in plan["reviewers"]:
        found = find_role(roles, role)
        rows.append({"role": role, "model": plan["models"][role], "status": found["verdict"] if found else "missing"})
    return rows


def roles_left_out(plan):
    """Roles of the PR's level that a small diff does not need."""
    if not plan or not plan.get("small_diff"):
        return []
    level = next((m for m in plan["matched_levels"] if m["level"] == plan["level"]), {"reviewers": []})
    return [role for role in level["reviewers"] if role not in plan["reviewers"]]


def count_interventions(comments):
    """(counts per kind, bad kinds) from trusted comments. One line per comment counts: the first intervention or override line."""
    counts = {k: 0 for k in INTERVENTION_KINDS}
    bad = set()
    for c in comments:
        if not trusted(c):
            continue
        for ln in (c.get("body") or "").splitlines():
            m = INTERVENTION_RE.match(ln)
            if m and m.group(1) in INTERVENTION_KINDS:
                counts[m.group(1)] += 1
            elif m:
                bad.add(m.group(1))
            elif OVERRIDE_RE.match(ln):
                counts["override"] += 1
            else:
                continue
            break
    return counts, bad


def summarise(
    meta,
    comments,
    files,
    commits,
    checks,
    plan=None,
    titles=None,
    now=None,
    base_merges=frozenset(),
    *,
    statuses=(),
):
    """Turn raw API data into a plain dict the renderer uses. `plan` is a triage result.

    gate.py reads commit statuses itself, so only the report passes `statuses`."""
    checks = [r for r in checks if check_key(r.get("name", "")) not in IGNORED_CHECKS]
    humans = [c for c in comments if not is_bot(c) and MARKER not in (c.get("body") or "")]
    ignored = []  # untrusted verdicts and overrides: listed, never counted
    kept = []
    for c in humans:
        if trusted(c):
            kept.append(c)
            continue
        lines = (c.get("body") or "").splitlines()
        first = next((ln for ln in lines if ln.strip()), "")
        kinds = (["verdict"] if VERDICT_RE.match(first) else []) + (
            ["override"] if any(OVERRIDE_RE.match(ln) for ln in lines) else []
        )
        login = (c.get("user") or {}).get("login", "")
        association = c.get("author_association") or "none"
        ignored.extend({"kind": k, "login": login, "association": association} for k in kinds)

    verdicts = {}  # role -> list of verdict dicts, oldest first
    changes = []  # every CHANGES verdict, any role, in comment order
    override = None  # latest trusted `Orchestrator: gate override <reason>`
    fixes = []  # (index, line) for every worker line with `fixed in`
    orchestrator = []  # (line, link)
    replies = {}  # source link -> (timestamp, login, preview)
    first_review = min((c.get("created_at") or "" for c in kept if verdict_line(c.get("body"))), default=None)
    interventions, bad_kinds = count_interventions(kept)

    for idx, c in enumerate(kept):
        lines = (c.get("body") or "").splitlines()
        link = c.get("html_url", "")
        found = verdict_line(c.get("body"))
        if found:
            role, verdict = found
            record = {
                "index": idx,
                "role": role,
                "verdict": verdict,
                "blockers": numbered(lines, "Blocker", "B"),
                "notes": tagged(lines, "Follow-up", "F"),
                "unchecked": tagged(lines, "Not checked", "X"),
                "link": link,
                "created_at": c.get("created_at"),
                "head": head_line(lines),
            }
            verdicts.setdefault(role, []).append(record)
            if verdict == "CHANGES":
                changes.append(record)
        else:
            fixes.extend((idx, ln.strip()) for ln in lines if FIXED_RE.search(ln))
            at = c.get("created_at") or ""
            after_review = first_review is not None and (at > first_review or (at == first_review and verdicts))
            first = next((ln.strip() for ln in lines if ln.strip()), "")
            if after_review and first and re.fullmatch(r"https://github\.com/[^\s()<>]+#issuecomment-[0-9]+", link):
                login = (c.get("user") or {}).get("login") or "Unknown author"
                preview = code(shorten(expand_label(first), 160))
                replies.setdefault(link, (at, login, preview))
        orchestrator.extend((ln.strip(), link) for ln in lines if ln.strip().startswith("Orchestrator:"))
        for ln in lines:
            m = OVERRIDE_RE.match(ln)
            if m:
                login = (c.get("user") or {}).get("login", "")
                override = {"login": login, "reason": m.group(1), "link": link}

    if bad_kinds:
        print(
            f"warning: unknown intervention kind(s) {', '.join(sorted(bad_kinds))} not counted; "
            f"valid kinds: {', '.join(INTERVENTION_KINDS)}",
            file=sys.stderr,
        )
    roles = []
    followups = []
    unchecked = []
    blockers_out = []
    pushed = last_push(commits, base_merges)
    for role in sorted(verdicts):
        history = verdicts[role]
        latest = history[-1]
        followups.extend((role, note, latest["link"]) for note in dict.fromkeys(latest["notes"]))
        unchecked.extend((role, gap, latest["link"]) for gap in dict.fromkeys(latest["unchecked"]))
        open_list = []
        if latest["verdict"] == "CHANGES":
            open_list = open_blockers(latest, changes, fixes)
        # A role that once asked for CHANGES needs a PASS after the last push; PASS-only roles keep theirs.
        # gate.py also expires a PASS-only role when a later push raises the triage level.
        passed_at = parse_time(latest.get("created_at"))
        stale = bool(
            latest["verdict"] == "PASS"
            and any(v["verdict"] == "CHANGES" for v in history)
            and pushed
            and passed_at
            and passed_at < pushed
        )
        roles.append(
            {
                "role": role,
                "verdict": latest["verdict"],
                "round": len(history),
                "history": history,
                "link": latest["link"],
                "open": open_list,
                "changes_asked": latest["verdict"] == "CHANGES",
                "stale": stale,
                "at": latest.get("created_at"),
                "head": latest.get("head"),
            }
        )
        blockers_out.extend((role, text, latest["link"]) for text in open_list)

    by_name = {}
    for run in checks:
        name = run.get("name", "")
        if name not in by_name or run["id"] > by_name[name]["id"]:
            by_name[name] = run
    check_rows = []
    for name in sorted(by_name):
        run = by_name[name]
        if run.get("status") != "completed":
            state = "pending"
        else:
            state = run.get("conclusion") or "unknown"
        check_rows.append({"name": name, "state": state, "link": run.get("html_url", "")})
    for st in statuses:
        if st["context"] not in IGNORED_CHECKS:
            state = "failure" if st["state"] == "error" else st["state"]
            check_rows.append({"name": st["context"], "state": state, "link": st.get("target_url") or ""})

    max_round = max((r["round"] for r in roles), default=0)
    failed = [c for c in check_rows if c["state"] in FAILED_CONCLUSIONS]
    pending = [c for c in check_rows if c["state"] == "pending"]
    # Without a plan (no rules), every role that spoke counts as required.
    required = (
        required_rows(plan, roles)
        if plan
        else [{"role": r["role"], "model": None, "status": r["verdict"]} for r in roles]
    )
    missing = [r for r in required if r["status"] == "missing"]

    if max_round > ROUND_CAP:
        status = "Round cap reached"
    elif blockers_out or failed:
        status = "Changes asked"
    elif pending:
        status = "Waiting on CI"
    elif not roles or missing:
        status = "Waiting on review"
    elif any(r["changes_asked"] or r["stale"] for r in roles):
        status = "Waiting on re-review"
    else:
        status = "Ready"

    return {
        "number": meta["number"],
        "title": meta.get("title", ""),
        "created_at": meta.get("created_at"),
        "merged_at": meta.get("merged_at"),
        "closed": meta.get("state") == "closed" or bool(meta.get("closed_at")),
        "closed_at": meta.get("closed_at"),
        "url": meta.get("html_url"),
        "additions": sum((file_churn(f) or (0, 0))[0] for f in files),
        "deletions": sum((file_churn(f) or (0, 0))[1] for f in files),
        "changed_files": meta.get("changed_files", len(files)),
        "pr_churn": file_churn(meta),
        "commit_count": len(commits),
        "now": now or datetime.now(timezone.utc),
        "tickets": [(n, (titles or {}).get(n)) for n in ticket_numbers(meta.get("body"))],
        "base": meta["base"]["ref"],
        "head": meta["head"]["sha"],
        "level": plan["level"] if plan else None,
        "level_name": (plan.get("means") or plan["name"]) if plan else None,
        "reason": plan.get("reason") if plan else None,
        "level_of": {p: L for L, ps in plan.get("files", {}).items() for p in ps} if plan else {},
        "areas": plan.get("areas", area_table()) if plan else area_table(),
        "required": required,
        "left_out": roles_left_out(plan),
        "status": status,
        "max_round": max_round,
        "roles": roles,
        "blockers": blockers_out,
        "followups": followups,
        "unchecked": unchecked,
        "blocker_log": blocker_log(changes, verdicts, fixes, kept, commits),
        "replies": sorted(replies.items(), key=lambda item: item[1][0]),
        "ignored": ignored,
        "bad_titles": [
            c["commit"]["message"].splitlines()[0]
            for c in commits
            if not CONVENTIONAL_RE.match(c["commit"]["message"].splitlines()[0])
        ],
        "override": override,
        "interventions": interventions,
        "orchestrator": orchestrator,
        "checks": check_rows,
        "files": files,
    }


# ---------- rendering ----------


def rank(level):
    return int(level[1:])


def ago(a, b):
    m = int((b - a).total_seconds() // 60)
    return f"{m} min" if m < 120 else f"{m // 60} h" if m < 2880 else f"{m // 1440} days"


def area_of(path, areas):
    return next((name for name, rx in areas if re.search(rx, path)), "Other")


def review_is_stale(row, head):
    return row["stale"] or bool(row["verdict"] == "PASS" and row["head"] and row["head"] != head)


def next_action(s):
    """Icon and one line: what happens next, and who does it."""
    missing = [r["role"] for r in s["required"] if r["status"] not in ("PASS", "CHANGES")]
    # A role that asked for changes must look again once its blockers are cleared, so it is due too.
    stale = [r["role"] for r in s["roles"] if review_is_stale(r, s["head"]) or (r["changes_asked"] and not r["open"])]
    failing = any(c["state"] in FAILED_CONCLUSIONS for c in s["checks"])
    pending = any(c["state"] == "pending" for c in s["checks"])
    names = ", ".join(quote(x) for x in missing + stale)
    if s["merged_at"]:
        n = len(s["followups"])
        if not (n or s["replies"]):
            return "NOTE", f"Merged {s['merged_at'][:10]}. The reviews left no follow-ups."
        return (
            "NOTE",
            f"Merged {s['merged_at'][:10]}. Latest reviews contain {n} nonblocking note{'s' * (n != 1)}. "
            "**Orchestrator** checks outcomes before filing tickets.",
        )
    if s["closed"]:
        return "NOTE", "Closed without merge. No action remains."
    if s["status"] == "Round cap reached":
        return "CAUTION", "**Owner** reviews the round cap."
    if s["blockers"]:
        n = len(s["blockers"])
        who = ", ".join(dict.fromkeys(quote(role) for role, _, _ in s["blockers"]))
        return (
            "CAUTION",
            f"**Worker** fixes {n} blocker{'s' * (n != 1)} below, then {who} look{'s' * (who.count(',') == 0)} again.",
        )
    if failing:
        return "CAUTION", "**Worker** checks CI failures."
    if pending:
        after = "runs the reviewers" if (missing or stale) and not s["override"] else "checks the gate"
        return "IMPORTANT", f"Waiting on CI. Then the **orchestrator** {after}."
    if any(c["state"] not in ("success", "neutral", "skipped") for c in s["checks"]):
        return "IMPORTANT", "CI status is incomplete. **Orchestrator** checks live CI."
    if s["override"]:
        return "IMPORTANT", "Override recorded. **Orchestrator** checks the gate."
    if missing or stale or s["status"] == "Waiting on review":
        return "IMPORTANT", f"**Orchestrator** runs reviewers: {names or 'the required roles'}."
    if not s["checks"]:
        return "IMPORTANT", "Reviewers pass. No CI checks observed. **Orchestrator** checks the gate."
    return "IMPORTANT", "Reviewers pass. **Orchestrator** checks the gate."


def bar(added, removed, total, width=10):
    """Squares that GitHub shows in colour: the share of `total` that is added and removed, then the rest."""
    churn = added + removed
    if not churn:
        return ""
    n = max(1, round(churn / total * width))
    green = round(n * added / churn)
    squares = "🟩" * green + "🟥" * (n - green) + "⬜" * (width - n)
    return "\u2060".join(squares)  # word joiners keep the bar on one line


def file_churn(record):
    counts = record.get("additions"), record.get("deletions")
    if all(type(n) is int and n >= 0 for n in counts):
        return counts
    return None


def measured_churn(file):
    counts = file_churn(file)
    if file.get("binary") or counts is None:
        return None
    if counts == (0, 0) and not file.get("patch") and file.get("status") not in ("renamed", "copied"):
        return None  # The API can report zero for binary files with no line diff.
    return counts


def file_sizes(s):
    sizes = [(f, measured_churn(f)) for f in s["files"]]
    sizes.sort(key=lambda item: (item[1] is None, -sum(item[1] or ()), item[0]["filename"]))
    observed = s["additions"], s["deletions"]
    complete = len(sizes) == s["changed_files"] and all(counts is not None for _, counts in sizes)
    totals = s["pr_churn"]
    if totals is None:
        totals = observed if complete else None
    elif any(count > total for count, total in zip(observed, totals)) or (complete and totals != observed):
        totals = None
    return sizes, totals


def file_link(path, pr_url, name=None):
    label = code(name or path)
    # GitHub names each file in the diff view by the sha256 of its path.
    return review_link(label, f"{pr_url}/files#diff-{hashlib.sha256(path.encode()).hexdigest()}" if pr_url else "")


def share_of(counts, total):
    if counts is None or not total:
        return "—"
    changed = sum(counts)
    percent = 100 * changed / total
    if 0 < percent < 1:
        return "<1%"
    return ">99%" if changed < total and percent >= 99.5 else f"{percent:.0f}%"


def file_label(file, pr_url):
    return file_link(file["filename"], pr_url) + (" (new)" if file.get("status") == "added" else "")


def file_list(sizes, totals, pr_url, tags):
    """The main files, one block each, so that a phone shows the whole bar."""
    total, lines = sum(totals or ()), []
    for file, counts in sizes:
        label = file_label(file, pr_url)
        label += "".join(f" · **{tag}**" for tag, path in tags.items() if path == file["filename"])
        if counts is None:
            lines.append(f"- {label}<br>Line count unavailable")
            continue
        share = f" · {share_of(counts, total)} of PR" if total else ""
        line = f"- {label}<br>{sum(counts)} changed{share} · +{counts[0]} / −{counts[1]}"
        lines.append(line + (f"<br>{bar(*counts, total)}" if total and sum(counts) else ""))
    return lines


def size_table(sizes, totals, areas, pr_url=None):
    total = sum(totals or ())
    lines = ["| File | Changed lines | Share of PR | 🟩 added · 🟥 removed | Area |", "|:--|--:|--:|:--|:--|"]
    for file, counts in sizes:
        count = f"{sum(counts)} (+{counts[0]} −{counts[1]})" if counts is not None else "Unavailable"
        graphic = bar(*counts, total) if counts is not None and total else ""
        area = quote(area_of(file["filename"], areas))
        lines.append(f"| {cell(file_label(file, pr_url))} | {count} | {share_of(counts, total)} | {graphic} | {area} |")
    return lines


def cell(text):
    return text.replace("|", "\\|")


def review_link(label, link):
    return f"[{label}]({link})" if link else label


def github_pr_url(url, number):
    pattern = rf"https://github\.com/[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+/pull/{re.escape(str(number))}/?"
    if url and re.fullmatch(pattern, url) and url.split("/")[4] not in {".", ".."}:
        return url.rstrip("/")
    return None


def render_review(s, comments_url):
    required = [(req["role"], find_role(s["roles"], req["role"])) for req in s["required"]]

    override = s["override"]
    waived = override and re.match(rf"for all review roles on #{s['number']}\.(?:\s|$)", override["reason"])
    closed = s["merged_at"] or s["closed"]
    tally = Counter()
    shown = {row["role"] for _, row in required if row}
    rows = required + [(row["role"], row) for row in s["roles"] if row["open"] and row["role"] not in shown]
    history, items = [], []
    for role, row in rows:
        label = quote(row["role"] if row else role)
        checked = " "
        if row is None:
            status = kind = "not run"
            if waived:
                status = kind = "skipped by override"
                if override["link"]:
                    status += " · " + review_link("Full reason", override["link"])
        else:
            label = review_link(label, row["link"])
            if review_is_stale(row, s["head"]):
                kind = "stale"
                status = "⚠️ pass on an older commit · " + ("not repeated" if closed else "re-review")
            elif row["changes_asked"] and row["history"][-1]["blockers"] and not row["open"]:
                kind = "stale"
                status = "⚠️ fixes reported · " + ("not reviewed again" if closed else "re-review")
            elif row["changes_asked"]:
                status, kind = "changes requested", "asked for changes"
            else:
                checked, status, kind = "x", "pass", "pass"
            if row["round"] > 1:
                rounds = [
                    review_link(f"{i}. {item['verdict'].lower()}", item["link"])
                    for i, item in enumerate(row["history"], 1)
                ]
                history.append(f"- **{quote(row['role'])}** · " + " → ".join(rounds))
        tally[kind] += (role, row) in required
        items.append(f"- [{checked}] {label} · {status}")
        if row:
            items.extend(f"  - **Blocker** · {quote(blocker)}" for blocker in row["open"])
    items.extend(f"- {quote(role)} · not required for a small diff" for role in s["left_out"])
    passed = tally.pop("pass", 0)
    summary = f"**{passed}/{len(required)} required reviews pass**"
    if required and passed == len(required) and not s["blockers"]:
        summary += " · Complete"
    summary += "".join(f" · {n} {kind}" for kind, n in tally.items() if n)
    if not s["roles"]:
        summary += " · " + review_link("PR comments", comments_url)
    o = ["### Review", "", summary, "", *items]
    if history:
        o += ["", "<details><summary>Review history</summary>", "", *history, "", "</details>"]
    return o + render_blockers(s["blocker_log"], comments_url)


def render_blockers(log, pr_url):
    """Each blocker with what the worker reported and what the reviewer then said, kept apart."""
    if all(b["latest"] and not b["fix"] for b in log):
        return []  # the open ones are in the review list
    rows, tally = [], Counter()
    for b in log:
        row = f"- **{quote(b['role'])}** round {b['round']} · {review_link('Blocker ' + str(b['number']), b['link'])}"
        row += f" · {quote(shorten(b['text'], 300))}"
        if b["fix"]:
            sha = f"`{b['fix']['sha'][:7]}`"
            if pr_url:
                sha = review_link(sha, f"{pr_url.rsplit('/pull/', 1)[0]}/commit/{b['fix']['sha']}")
            row += f" · Reported fixed in {sha} ({review_link('comment', b['fix']['link'])})"
        if b["passed"]:
            kind, end = "passed on a later review", review_link("Passed on a later review", b["passed"])
        elif b["fix"]:
            kind = end = "not verified"
        elif b["latest"]:
            kind = end = "open"
        else:
            kind = end = "no fix reported"
        tally[kind] += 1
        rows.append(f"{row} · {end}")
    counts = "".join(f" · {n} {kind}" for kind, n in tally.items())
    return [
        "",
        f"<details><summary>Blockers raised · {len(log)}{counts}</summary>",
        "",
        *capped(rows, pr_url),
        "",
        "</details>",
    ]


def shorten(text, limit):
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def capped(rows, pr_url, limit=5000):
    """The rows that fit in `limit` characters, then a count of the rest."""
    out, rows = [], list(rows)
    for i, row in enumerate(rows):
        limit -= len(row) + 1
        if limit < 0:
            return [*out, f"- {len(rows) - i} more in {review_link('PR comments', pr_url)}."]
        out.append(row)
    return out


def render_followups(s, pr_url):
    notes, unchecked, replies = s["followups"], s["unchecked"], s["replies"]
    if not (notes or unchecked or replies):
        return []
    gaps = f" · {len(unchecked)} not checked" if unchecked else ""
    o = [
        f"<details><summary>Follow-ups · {len(notes)} nonblocking note{'s' * (len(notes) != 1)}{gaps} · {len(replies)} repl{'y' if len(replies) == 1 else 'ies'}</summary>",
        "",
    ]
    groups = [
        (
            "Latest review notes",
            (
                f"- **{quote(role)}** · {quote(shorten(note, 800))} · {review_link('Source review', link)}"
                for role, note, link in notes
            ),
        ),
        (
            "Not checked by the latest reviews",
            (
                f"- **{quote(role)}** · {quote(shorten(gap, 800))} · {review_link('Source review', link)}"
                for role, gap, link in unchecked
            ),
        ),
        (
            "Discussion after the first review · reported updates, verification required",
            (
                f"- **{quote(login)}** · {preview} · {review_link('Source reply', link)}"
                for link, (_, login, preview) in replies
            ),
        ),
    ]
    for label, rows in groups:
        rows = capped(rows, pr_url)
        if rows:
            o += [f"**{label}**", "", *rows, ""]
    return [*o, "</details>", ""]


def render(s, size_reasons=()):
    pr_url = github_pr_url(s["url"], s["number"])
    callout, nxt = next_action(s)  # GitHub draws CAUTION in red, IMPORTANT in purple and NOTE in blue
    o = [MARKER, f"### {quote(s['title'])}", "", f"> [!{callout}]", f"> {nxt}", ""]

    # what changed and why
    tickets = (
        " · ".join(f"#{n}" + (f" {quote(t)}" if t and t != s["title"] else "") for n, t in s["tickets"])
        or "no ticket linked"
    )
    merged = bool(s["merged_at"])
    end = parse_time(s["merged_at"] or s["closed_at"]) or s["now"]
    age = f"open {ago(parse_time(s['created_at']) or end, end)}"
    if merged:
        age = f"merged after {ago(parse_time(s['created_at']) or end, end)}"
    elif s["closed"]:
        age = f"closed {s['closed_at'][:10]}" if s["closed_at"] else "closed"
    sizes, totals = file_sizes(s)
    churn = "Line count unavailable"
    if totals is not None:
        count = sum(totals)
        churn = f"{count} changed line{'s' * (count != 1)} · +{totals[0]} / −{totals[1]}"
    o += [f"**Why** · {tickets}", ""]

    lv = s["level_of"]
    first = sorted(sizes, key=lambda item: -rank(lv.get(item[0]["filename"], "S0")))
    facts = {}
    if s["level"]:
        facts["Risk"] = f"**{s['level']}** {quote(s['level_name'])}"
        if s["reason"] and s["reason"].get("file"):
            facts["Risk"] += f", set by {cell(code(s['reason']['file']))}"
        facts["Risk"] += "<br>Local review rules"
    if first:
        paths = [f["filename"] for f, _ in first[:3]]
        names = [path.rsplit("/", 1)[-1] for path in paths]
        # A file name alone fits on a phone. The list below has the full path.
        facts["Read first"] = "<br>".join(
            f"{cell(file_link(path, pr_url, name if names.count(name) == 1 else None))} {lv.get(path, 'S0')}"
            for path, name in zip(paths, names, strict=True)
        )
    if facts:
        o += [f"| {' | '.join(facts)} |", "|" + ":--|" * len(facts), f"| {' | '.join(facts.values())} |", ""]

    ok = [c for c in s["checks"] if c["state"] == "success"]
    counts = Counter(c["state"] for c in s["checks"])
    failed = [c for c in s["checks"] if c["state"] in FAILED_CONCLUSIONS]
    ci = f"{len(ok)} of {len(s['checks'])} checks pass" if s["checks"] else "No checks observed"
    for state in ("neutral", "skipped"):
        if counts[state]:
            ci += f" · {counts[state]} {state}"
    if failed:
        ci += f" · Failed: {quote(failed[0]['name'])}"
        if len(failed) > 1:
            ci += f" (+{len(failed) - 1} more)"
    live = f" · [Live checks]({pr_url}/checks)" if pr_url else ""
    o += [f"**CI** · {ci}{live}", ""]

    if size_reasons and not (merged or s["closed"]):
        o += ["**⚠️ Oversized PR**", "", *(f"- {quote(reason)}" for reason in size_reasons), ""]
    override = s["override"]
    long_override = override and len(override["reason"]) > 160
    if override:
        reason = f" · {quote(shorten(override['reason'], 160))}"
        source = ""
        if override["link"]:
            source = " " + review_link("Comment", override["link"])
        elif pr_url:
            source = " " + review_link("PR comments", pr_url)
        o += [f"**Override recorded**{reason}{source}", ""]

    o += render_review(s, pr_url)
    o.append("")

    files = f"{s['changed_files']} file{'s' * (s['changed_files'] != 1)} · {churn}"
    commits = f"{s['commit_count']} commit{'s' * (s['commit_count'] != 1)}"
    changed = ["### Changed files", "", f"{review_link(files, pr_url and f'{pr_url}/files')} · {commits} · {age}", ""]
    if sizes:
        top, tags = sizes[:3], {}
        if len(sizes) > 1 and sizes[0][1]:
            tags["Largest"] = sizes[0][0]["filename"]
            if len({lv.get(f["filename"], "S0") for f, _ in sizes}) > 1:
                tags["Highest risk"] = first[0][0]["filename"]
                top += [first[0]] * (first[0] not in top)
        changed += [*file_list(top, totals, pr_url, tags), ""]
        if totals and sum(totals):
            changed += ["🟩 added · 🟥 removed · ⬜ the rest of the PR", ""]
        if totals is not None or len(sizes) > 1:
            note = "Changed lines = additions + deletions."
            if len(sizes) > 1:
                note += " Shares use the total changed lines in the PR."
            changed += [f"<sub>{note}</sub>", ""]

    # evidence
    evidence = []
    if long_override:
        evidence.append(f"- **Override reason** · {quote(shorten(override['reason'], 800))}")
    for c in s["checks"]:
        name = quote(c["name"])
        link = f"[{name}]({c['link']})" if c["link"] else name
        evidence.append(f"- {link} · {c['state'].replace('pending', 'running')}")
    if s["ignored"]:
        n = len(s["ignored"])
        evidence.append(f"- **Ignored** · {n} verdict{'s' * (n != 1)} from untrusted authors")
    if s["bad_titles"]:
        titles = " · ".join(code(shorten(t, 160)) for t in s["bad_titles"][:10])
        if len(s["bad_titles"]) > 10:
            titles += f" · {len(s['bad_titles']) - 10} more"
        evidence.append(f"- **Commit titles** · Conventional Commits format required · {titles}")
    observed = s["now"].astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    head = code(s["head"][:7])
    if pr_url and re.fullmatch(r"[0-9a-fA-F]{40}", s["head"]):
        head = review_link(head, f"{pr_url}/commits/{s['head']}")
    foot = [f"<sub>Regenerated · {observed} · head {head}</sub>"]
    if evidence:
        foot = ["<details><summary>Evidence</summary>", "", *evidence, "", "</details>", "", *foot]

    followups = render_followups(s, pr_url)
    if followups and length(o + changed + foot + followups) > GITHUB_BODY_LIMIT:
        source = review_link("PR comments", pr_url)
        followups = [f"**Follow-ups and replies** · See {source}.", ""]
    o += followups + changed
    if len(sizes) > 3:
        o += inventory(s, sizes, totals, pr_url, GITHUB_BODY_LIMIT - length(o + foot))
    o += foot
    body = "\n".join(o).rstrip("\n")
    if len(body) > GITHUB_BODY_LIMIT:
        body = body[: GITHUB_BODY_LIMIT - 200].rsplit("\n", 1)[0]
        body += "\n\n</details>" * (body.count("<details>") - body.count("</details>"))
        body += "\n\n_Report cut: too long for one comment._"
    return body


def length(lines):
    return sum(len(line) + 1 for line in lines)


def inventory(s, sizes, totals, pr_url, room):
    """The table of all files: with links if they fit, then without, then the largest files that fit."""
    title = "All changed files" if len(sizes) == s["changed_files"] else "Available changed files"
    room -= 300  # the lines around the table
    for url in (pr_url, None):
        table = size_table(sizes, totals, s["areas"], url)
        if length(table) <= room:
            break
    rest = []
    while len(table) > 2 and length(table) > room:
        table = table[: 2 + (len(table) - 2) * 9 // 10]
        more = len(sizes) - len(table) + 2
        rest = ["", f"{more} more in {review_link('Files changed', f'{pr_url}/files' if pr_url else '')}."]
    return [f"<details><summary>{title}</summary>", "", *table, *rest, "", "</details>", ""]


def build_report(
    meta,
    comments,
    files,
    commits,
    checks,
    plan=None,
    titles=None,
    now=None,
    base_merges=frozenset(),
    *,
    size_reasons=(),
    statuses=(),
):
    summary = summarise(meta, comments, files, commits, checks, plan, titles, now, base_merges, statuses=statuses)
    return render(summary, size_reasons)


# ---------- posting ----------


def find_sticky(comments, login):
    for c in comments:
        body = c.get("body") or ""
        if body.startswith(MARKER) and (is_bot(c) or (login and c["user"]["login"] == login)):
            return c
    return None


def current_login():
    try:
        return json.loads(gh_api("user"))["login"]
    except (GhError, KeyError, ValueError):
        return None  # Actions token: only the Bot comment is recognised


def post(repo, pr, body, comments):
    sticky = find_sticky(comments, current_login())
    if sticky:
        gh_api(f"repos/{repo}/issues/comments/{sticky['id']}", method="PATCH", body={"body": body})
        return "edited"
    gh_api(f"repos/{repo}/issues/{pr}/comments", method="POST", body={"body": body})
    return "created"


def default_rules_path():
    return os.environ.get("REVIEW_RULES") or os.path.join(".github", "review-rules.toml")


def validate_pr(value):
    if not PR_NUMBER_RE.fullmatch(value or ""):
        raise argparse.ArgumentTypeError("PR number must be digits")
    return int(value)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("pr", type=validate_pr)
    ap.add_argument("--post", action="store_true", help="create or edit the sticky comment")
    ap.add_argument(
        "--repo", default=os.environ.get("GITHUB_REPOSITORY"), help="OWNER/NAME (default: GITHUB_REPOSITORY)"
    )
    ap.add_argument("--rules", default=None, help="rules file (default: REVIEW_RULES or .github/review-rules.toml)")
    args = ap.parse_args(argv)
    if not REPO_RE.fullmatch(args.repo or ""):
        ap.error("pass --repo OWNER/NAME (GITHUB_REPOSITORY is not set)")
    rules_path = args.rules or default_rules_path()
    if not os.path.isfile(rules_path):
        ap.error(f"rules file not found: {rules_path}")
    try:
        data = fetch(args.repo, args.pr)
        import triage  # lazy: triage imports this module

        rules = triage.load_rules(rules_path)
        plan = triage.build_result(
            args.pr,
            data["meta"]["base"]["ref"],
            triage.changed_paths(data["files"]),
            rules,
            triage.changed_lines(data["files"]),
        )
        body = build_report(
            data["meta"],
            data["comments"],
            data["files"],
            data["commits"],
            data["checks"],
            plan,
            data["titles"],
            base_merges=data["base_merges"],
            size_reasons=triage.size_unmet(data, rules),
            statuses=data.get("statuses", ()),
        )
        print(body)
        if args.post:
            action = post(args.repo, args.pr, body, data["comments"])
            print(f"sticky comment {action}", file=sys.stderr)
    except GhError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
