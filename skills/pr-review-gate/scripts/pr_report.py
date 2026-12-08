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
  The old short label `B:` is accepted too. `Follow-up:` (or `F:`) lines are notes.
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
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone

MARKER = "<!-- pr-report -->"
ROUND_CAP = 3
GITHUB_BODY_LIMIT = 65000

PR_NUMBER_RE = re.compile(r"[0-9]{1,9}")
REPO_RE = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
VERDICT_RE = re.compile(r"^\s*([A-Za-z][A-Za-z /&-]{0,40}?)\s*:\s*(PASS|CHANGES)[\s.,;!:\u2013\u2014-]*$")
TAG_LINE_RE = r"^\s*(?:{tags}):\s*(.*\S)\s*$"
FIXED_RE = re.compile(r"fixed in\s+[0-9a-f]{7,40}", re.IGNORECASE)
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
        "base_merges": base_merge_shas(repo, commits, files, meta["base"]["ref"]),
        "checks": gh_list(f"{base}/commits/{meta['head']['sha']}/check-runs", key="check_runs"),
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


def base_merge_shas(repo, commits, files, base_ref):
    """Shas of merges that bring in only the base branch: the merged parent is on the base branch, and the
    merge changes no PR file against its first (PR-side) parent. These are not code pushes."""
    pr_files = {f["filename"] for f in files}
    found = set()
    for c in commits or []:
        parents = c.get("parents") or []
        if len(parents) == 2:
            on_base = json.loads(gh_api(f"repos/{repo}/compare/{base_ref}...{parents[1]['sha']}"))
            if on_base.get("status") not in ("behind", "identical"):
                continue  # merged another branch, not the base: its code needs review
            compared = json.loads(gh_api(f"repos/{repo}/compare/{parents[0]['sha']}...{c['sha']}"))
            # A merge that changes a PR file (conflict fix, hand edit) is a code push.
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


def tagged(lines, *tags):
    """Text of every line that starts with one of `tags` (`Blocker:`, `B:`, ...). Case-sensitive."""
    alts = "|".join(re.escape(t) for t in tags)
    rx = re.compile(TAG_LINE_RE.format(tags=alts))
    out = []
    for line in lines:
        m = rx.match(line)
        if m:
            out.append(m.group(1).strip())
    return out


def quote(text):
    """Neutralise user text: no mentions, no marker or HTML, no table breaks, no fake links or images."""
    text = text.replace("`", "'").replace("@", "@\u200b")
    text = text.replace("<", "&lt;").replace(">", "&gt;").replace("|", "\\|")
    return text.replace("[", "\\[").replace("]", "\\]").replace("!", "\\!")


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


def open_blockers(verdict, changes, fixes):
    """Blockers of one CHANGES verdict that no later fix line clears.

    `changes`: every CHANGES verdict dict. `fixes`: (comment index, line) for each worker line with `fixed in`.
    """
    still_open = []
    for n, text in enumerate(verdict["blockers"], 1):
        loc = LOCATION_RE.search(text)
        loc = loc.group(0) if loc else None
        later = [(idx, line) for idx, line in fixes if idx > verdict["index"]]
        if not any(clears(n, loc, verdict, changes, idx, line) for idx, line in later):
            still_open.append(text)
    return still_open


def required_rows(plan, roles):
    """One row per required role: the model, and PASS / CHANGES / missing from its latest verdict."""
    rows = []
    for role in plan["reviewers"]:
        found = find_role(roles, role)
        rows.append({"role": role, "model": plan["models"][role], "status": found["verdict"] if found else "missing"})
    return rows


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


def summarise(meta, comments, files, commits, checks, plan=None, titles=None, now=None, base_merges=frozenset()):
    """Turn raw API data into a plain dict the renderer uses. `plan` is a triage result."""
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
    followups = []  # (role, text, link)
    interventions, bad_kinds = count_interventions(kept)

    for idx, c in enumerate(kept):
        lines = (c.get("body") or "").splitlines()
        link = c.get("html_url", "")
        found = verdict_line(c.get("body"))
        if found:
            role, verdict = found
            notes = tagged(lines, "Follow-up", "F")
            record = {
                "index": idx,
                "role": role,
                "verdict": verdict,
                "blockers": tagged(lines, "Blocker", "B"),
                "link": link,
                "created_at": c.get("created_at"),
                "head": head_line(lines),
            }
            verdicts.setdefault(role, []).append(record)
            if verdict == "CHANGES":
                changes.append(record)
            followups.extend((role, t, link) for t in notes)
        else:
            fixes.extend((idx, ln.strip()) for ln in lines if FIXED_RE.search(ln))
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
    blockers_out = []
    pushed = last_push(commits, base_merges)
    for role in sorted(verdicts):
        history = verdicts[role]
        latest = history[-1]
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
                "trail": [v["verdict"] for v in history],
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
        "additions": sum(f["additions"] for f in files),
        "deletions": sum(f["deletions"] for f in files),
        "changed_files": len(files),
        "commit_count": len(commits),
        "now": now or datetime.now(timezone.utc),
        "tickets": [(n, (titles or {}).get(n)) for n in ticket_numbers(meta.get("body"))],
        "base": meta["base"]["ref"],
        "head": meta["head"]["sha"][:7],
        "level": plan["level"] if plan else None,
        "level_name": (plan.get("means") or plan["name"]) if plan else None,
        "reason": plan.get("reason") if plan else None,
        "level_of": {p: L for L, ps in plan.get("files", {}).items() for p in ps} if plan else {},
        "areas": plan.get("areas", area_table()) if plan else area_table(),
        "required": required,
        "status": status,
        "max_round": max_round,
        "roles": roles,
        "blockers": blockers_out,
        "followups": followups,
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

MARK = {"PASS": "✅", "CHANGES": "❌"}


def rank(level):
    return int(level[1:])


def ago(a, b):
    m = int((b - a).total_seconds() // 60)
    return f"{m} min" if m < 120 else f"{m // 60} h" if m < 2880 else f"{m // 1440} days"


def area_of(path, areas):
    return next((name for name, rx in areas if re.search(rx, path)), "Other")


def next_action(s):
    """Icon and one line: what happens next, and who does it."""
    missing = [r["role"] for r in s["required"] if r["status"] not in ("PASS", "CHANGES")]
    # A role that asked for changes must look again once its blockers are cleared, so it is due too.
    stale = [r["role"] for r in s["roles"] if r["stale"] or (r["changes_asked"] and not r["open"])]
    failing = [c["name"] for c in s["checks"] if c["state"] not in ("success", "neutral", "skipped", "pending")]
    pending = [c["name"] for c in s["checks"] if c["state"] == "pending"]
    names = ", ".join(quote(x) for x in missing + stale)
    if s["merged_at"]:
        links = {r["link"] for r in s["roles"]}
        nfu = len({(r, x) for r, x, link in s["followups"] if link in links})
        tail = f" {nfu} follow-ups to file as tickets (**orchestrator**)." if nfu else " Nothing left to do."
        return "🟣", f"Merged {s['merged_at'][:10]}.{tail}"
    if s["override"]:
        return "🟢", f"Owner override ({quote(s['override']['reason'])}). **Orchestrator** merges."
    if s["status"] == "Round cap reached":
        return "🔴", "Round cap reached. **Owner** decides: merge, or split the ticket."
    if s["blockers"]:
        n = len(s["blockers"])
        who = ", ".join(dict.fromkeys(role for role, _, _ in s["blockers"]))
        return (
            "🔴",
            f"**Worker** fixes {n} blocker{'s' * (n != 1)} below, then {who} look{'s' * (who.count(',') == 0)} again.",
        )
    if failing:
        return "🔴", f"**Worker** fixes failing checks: {', '.join(quote(x) for x in failing)}."
    if pending:
        waiting = f"Waiting on CI ({', '.join(quote(x) for x in pending)})"
        return "🟡", waiting + (
            f", then **orchestrator** runs {len(missing + stale)} reviewers." if missing or stale else "."
        )
    if missing or stale or s["status"] == "Waiting on review":
        return "🟡", f"**Orchestrator** runs reviewers: {names or 'the required roles'}."
    return "🟢", "All reviewers pass and CI is green. **Orchestrator** merges."


def bar(a, dd, mx, width=16):
    n = max(1, round((a + dd) / mx * width))
    na = round(n * a / (a + dd)) if a + dd else 0
    return "`" + "█" * na + "░" * (n - na) + "`"  # code span: monospace, so bar length = line count


def render(s):
    icon, nxt = next_action(s)
    o = [MARKER, f"## {icon} {nxt}", ""]

    # what changed and why
    tickets = (
        " · ".join(f"#{n}" + (f" {quote(t)}" if t and t != s["title"] else "") for n, t in s["tickets"])
        or "no ticket linked"
    )
    merged = bool(s["merged_at"])
    end = parse_time(s["merged_at"]) if merged else s["now"]
    o += [
        f"**{quote(s['title'])}**",
        "",
        f"**Why** · {tickets}  ",
        f"**Size** · {s['changed_files']} files · +{s['additions']} −{s['deletions']} · "
        f"{s['commit_count']} commit{'s' * (s['commit_count'] != 1)} · "
        f"{'merged after ' if merged else 'open '}{ago(parse_time(s['created_at']) or end, end)}  ",
    ]
    if s["level"]:
        risk = f"**Risk** · **{s['level']}** {quote(s['level_name'])}"
        if s["reason"] and s["reason"].get("file"):
            risk += f", set by `{quote(s['reason']['file'])}`"
        o.append(risk)
    o.append("")

    groups = {}
    for f in s["files"]:
        g = groups.setdefault(area_of(f["filename"], s["areas"]), {"a": 0, "d": 0, "f": []})
        g["a"] += f["additions"]
        g["d"] += f["deletions"]
        g["f"].append(f)
    mx = max((g["a"] + g["d"] for g in groups.values()), default=0) or 1
    o += ["| Area | Lines | Share | Files |", "|:--|--:|:--|:--|"]
    for name, g in sorted(groups.items(), key=lambda kv: -(kv[1]["a"] + kv[1]["d"])):
        names = ", ".join(
            f"`{quote(f['filename'].rsplit('/', 1)[-1])}`" + ("&nbsp;(new)" if f["status"] == "added" else "")
            for f in g["f"]
        )
        o.append(f"| {quote(name)} | +{g['a']}&nbsp;−{g['d']} | {bar(g['a'], g['d'], mx)} | {names} |")
    lv = s["level_of"]
    first = sorted(s["files"], key=lambda f: (-rank(lv.get(f["filename"], "S0")), -(f["additions"] + f["deletions"])))
    o += [
        "",
        "█ added · ░ removed",
        "",
        "**Read first** · " + " · ".join(f"`{quote(f['filename'])}` {lv.get(f['filename'], 'S0')}" for f in first[:3]),
        "",
    ]

    # review: one row per required role, rounds with the verdict trail
    o += ["### Review", "", "| Reviewer | Rounds | Now | Open blocker |", "|:--|:--|:--|:--|"]
    for req in s["required"]:
        row = find_role(s["roles"], req["role"])
        if not row:
            o.append(f"| {quote(req['role'])} | 0 | ⏳ not run | — |")
            continue
        marks = f"{len(row['trail'])}&nbsp;·&nbsp;" + "&nbsp;".join(MARK[v] for v in row["trail"])  # nbsp: no wrap
        now = "⚠️ re-review" if row["stale"] else MARK[row["verdict"]] + " " + row["verdict"].lower()
        blocker = "<br>".join(quote(b) for b in row["open"]) or "—"
        o.append(f"| [{quote(row['role'])}]({row['link']}) | {marks} | {now} | {blocker} |")
    latest_links = {r["link"] for r in s["roles"]}
    fu = [(role, text, link) for role, text, link in s["followups"] if link in latest_links]
    if fu:
        o += ["", f"<details><summary>{len(fu)} follow-up{'s' * (len(fu) != 1)} (not blocking)</summary>", ""]
        o += [f"- **{quote(role)}** · {quote(text)} [↗]({link})" for role, text, link in fu]
        o += ["", "</details>"]
    o.append("")

    # evidence
    ok = [c for c in s["checks"] if c["state"] in ("success", "neutral", "skipped")]
    bad = [c for c in s["checks"] if c not in ok]
    o += [
        "### Evidence",
        "",
        f"**CI** · {len(ok)} of {len(s['checks'])} checks pass"
        + (
            ""
            if not bad
            else " · "
            + " · ".join(f"[{quote(c['name'])}]({c['link']}) {c['state'].replace('pending', 'running')}" for c in bad)
        ),
    ]
    if s["ignored"]:
        n = len(s["ignored"])
        o.append(f"  \n**Ignored** · {n} verdict{'s' * (n != 1)} from untrusted authors")
    if s.get("bad_titles"):
        o.append(
            "  \n**Commit titles** · not Conventional Commits: " + " · ".join(f"`{quote(t)}`" for t in s["bad_titles"])
        )
    o += [
        "",
        f"<sub>head `{s['head']}` · level {s['level'] or '-'} · reviewers from `review-rules.toml` · "
        "updated on each push and comment</sub>",
    ]

    body = "\n".join(o)
    if len(body) > GITHUB_BODY_LIMIT:
        body = body[: GITHUB_BODY_LIMIT - 200] + "\n\n_Report cut: too long for one comment._\n"
    return body


def build_report(meta, comments, files, commits, checks, plan=None, titles=None, now=None, base_merges=frozenset()):
    return render(summarise(meta, comments, files, commits, checks, plan, titles, now, base_merges))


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

        plan = triage.build_result(
            args.pr,
            data["meta"]["base"]["ref"],
            triage.changed_paths(data["files"]),
            triage.load_rules(rules_path),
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
