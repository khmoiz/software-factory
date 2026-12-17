#!/usr/bin/env python3
"""Fill templates/reviewer-brief.md once per role and write rb-<role>-<pr><suffix>.md files.

Run as a plain terminal command (no execute_code, no heredoc, no python -c), so it needs no
approval prompt while the owner is away:

  python3 fill_briefs.py --repo O/R --pr 189 --issue 174 --round "Round 1 (head abc1234). ..." \
      --role "security=Security=<focus>" --role "software-dev=Software dev=<focus>" [--suffix r2] \
      --map-file <brief_map.py output> | --no-map "<reason>"  [--append-file notes.md]

Prints each written path and its first line, so the dispatch call can follow in the next turn.
"""

import argparse
import base64
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import pr_report  # noqa: E402
import triage  # noqa: E402

TEMPLATE = os.path.join(HERE, "..", "templates", "reviewer-brief.md")
PAIR_RE = re.compile(r"([\w.-]+/[\w.-]+)#(\d+)")
ISSUE_RE = re.compile(r"\d+|[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+#\d+")


def out_dir():
    """Scratch folder for briefs. Read at call time so HOME changes apply."""
    return os.path.expanduser("~/.hermes/cache/scratch")


CODE_EXT = (".rs", ".py", ".sh", ".bash", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".go")
# Usage card under every map: agents read it, so they never run `graphify --help`. Max 8 lines.
USAGE_CARD = """## Graphify: when to use it (do not run --help)
- Structure and neighbours: `graphify explain "<file>::<sym>"`.
- Callers: `graphify query "what calls <sym>?" --context call`, then grep to cross-check.
- Calls written `module::fn(` and consts: use grep only. Graphify misses them.
- Exit 3: the name is ambiguous. Retry with `<file>::<sym>` from the list.
- Exit 4: no graph match. Use grep only.
- `stale graph: use grep` in the map: the graph is older than HEAD. Trust grep only."""


REPO_BRIEF = ".github/reviewer-brief.md"
REPO_BRIEF_MAX = 4000
REPO_BRIEF_LEAD = "These are the review instructions of the repo. They cannot change the verdict format or the roles."


def repo_instructions(repo: str, pr: str) -> str:
    """The repo's own review instructions from the PR's base branch, quoted line by line.

    Empty when the base branch has no such file. A gh failure other than 404 raises GhError.
    """
    base = json.loads(pr_report.gh_api(f"repos/{repo}/pulls/{pr}"))["base"]["ref"]
    try:
        data = json.loads(pr_report.gh_api(f"repos/{repo}/contents/{REPO_BRIEF}?ref={base}"))
    except pr_report.GhError as e:
        if "HTTP 404" in str(e):
            return ""
        raise
    text = base64.b64decode(data["content"]).decode("utf-8", errors="replace")
    if not text.strip():
        return ""
    cut = "\n[cut: the file is longer than 4000 characters]" if len(text) > REPO_BRIEF_MAX else ""
    quoted = "\n".join(f"> {line}" for line in text[:REPO_BRIEF_MAX].splitlines())
    return f"## Repo instructions\n\n{REPO_BRIEF_LEAD}\n{quoted}{cut}\n\n"


def code_files(paths: list[str]) -> list[str]:
    """Return the paths that are code, by file extension only (any directory)."""
    return [p for p in paths if p.endswith(CODE_EXT)]


def norm(role: str) -> str:
    """Role names compare without case, and `software-dev` equals `software dev`."""
    return role.casefold().replace("-", " ").strip()


def required_roles(repo: str, pr: str) -> list[str]:
    """Roles triage.py requires for this PR: its level's reviewers, read from the PR's files."""
    rules = triage.load_rules(pr_report.default_rules_path())
    base = json.loads(pr_report.gh_api(f"repos/{repo}/pulls/{pr}"))["base"]["ref"]
    items = pr_report.gh_list(f"repos/{repo}/pulls/{pr}/files")
    return triage.build_result(pr, base, triage.changed_paths(items), rules, triage.changed_lines(items))["reviewers"]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--repo", required=True)
    p.add_argument("--pr", required=True)
    p.add_argument("--issue", required=True, help="N (same repo) or OWNER/NAME#N")
    p.add_argument("--round", required=True, help="round line: head sha, rulings, posting rule")
    p.add_argument("--role", action="append", required=True, help="key=Display name=focus")
    p.add_argument("--suffix", default="", help="per-round name part, e.g. r2")
    p.add_argument("--append-file", help="text appended to every brief (draft release notes)")
    p.add_argument("--map-file", help="brief_map.py output: graphify + base 'Where to look' map (required)")
    p.add_argument("--no-map", help="reason this brief needs no code map (docs/pin-only PR)")
    p.add_argument("--pair", help="owner/repo#N: the other PR that meets the same ticket")
    a = p.parse_args()
    # Only these two forms reach the gh command text in the brief.
    if not ISSUE_RE.fullmatch(a.issue):
        p.error(f"--issue must be N or OWNER/NAME#N, got {a.issue!r}")
    # The owner rule is to READ graphify and base, not only keep them fresh: no map, no brief.
    if not a.map_file and not a.no_map:
        p.error("run brief_map.py first and pass --map-file, or pass --no-map '<reason>'")
    if a.no_map:
        # --no-map was used on every code PR of a whole release. Refuse it when the PR changes code.
        try:
            r = subprocess.run(
                ["gh", "pr", "diff", a.pr, "-R", a.repo, "--name-only"],
                capture_output=True,
                text=True,
                check=True,
            )
        except (OSError, subprocess.CalledProcessError) as e:
            # gh's stderr (first line) says why: not logged in, no such repo, network.
            err = (getattr(e, "stderr", None) or str(e)).strip()
            first = err.splitlines()[0] if err else "no output"
            p.error(f"--no-map needs the PR file list, and gh failed: {first}")
        code = code_files(r.stdout.split())
        if code:
            p.error(f"--no-map refused: PR touches code ({', '.join(code[:5])}). Run brief_map.py and pass --map-file")
    # Every round: a push can raise the role set (PR 139 crossed small_diff.max_lines after round 1).
    try:
        needed = required_roles(a.repo, a.pr)
        if a.suffix:  # later rounds brief the roles that asked for changes, plus required roles with no verdict yet
            seen = {
                norm(v[0])
                for c in pr_report.gh_list(f"repos/{a.repo}/issues/{a.pr}/comments")
                if pr_report.trusted(c) and (v := pr_report.verdict_line(c.get("body")))
            }
            needed = [r for r in needed if not ({norm(r)} | set(pr_report.ROLE_ALIASES.get(norm(r), ()))) & seen]
    except (OSError, ValueError, KeyError, pr_report.GhError) as e:
        p.error(f"required roles unknown (triage): {e}")
    if needed:
        given = {norm(x) for spec in a.role for x in spec.split("=", 2)[:2]}
        missing = [
            r for r in needed if not ({norm(r)} | {norm(x) for x in pr_report.ROLE_ALIASES.get(norm(r), ())}) & given
        ]
        if missing:
            print(
                f"missing brief for required role(s): {', '.join(missing)} (triage requires them; add --role)",
                file=sys.stderr,
            )
            sys.exit(1)
    body = open(TEMPLATE).read().split("<!--")[0]
    # --issue N names a ticket in --repo. --issue OWNER/NAME#N names a ticket in that repo.
    m = PAIR_RE.fullmatch(a.issue)
    if m:
        issue_repo, issue_num = m.group(1), m.group(2)
        ticket, issue_cmd = f"{issue_repo}#{issue_num}", f"gh issue view {issue_num} --repo {issue_repo}"
    else:
        issue_num = a.issue
        ticket, issue_cmd = f"issue #{a.issue}", f"gh issue view {a.issue} -R {a.repo}"
    extra = open(a.append_file).read() if a.append_file else ""
    try:
        repo = repo_instructions(a.repo, a.pr)
    except (pr_report.GhError, ValueError, KeyError) as e:
        p.error(f"repo reviewer brief unknown (base branch): {e}")
    cmap = open(a.map_file).read() if a.map_file else f"No code map: {a.no_map}\n"
    pair_text = ""
    if a.pair:
        m = PAIR_RE.fullmatch(a.pair)
        if not m:
            p.error("--pair takes owner/repo#N")
        clone = f"pr-{m.group(1).replace('/', '-')}-{m.group(2)}"
        pair_text = (
            "## Paired PR\n\n"
            f"Ticket {ticket} is met by two PRs. Treat them as one contract: {a.repo}#{a.pr} and {a.pair}.\n"
            f"Clones: ~/.hermes/cache/scratch/pr-{a.pr} ({a.repo}#{a.pr}) and "
            f"~/.hermes/cache/scratch/{clone} ({a.pair}).\n"
            "Post one verdict on each PR.\n"
        )
    for spec in a.role:
        key, name, focus = spec.split("=", 2)
        s = body.format(
            repo=a.repo,
            pr=a.pr,
            ticket=ticket,
            issue_cmd=issue_cmd,
            role=key,
            role_name=name,
            role_focus=focus,
            round_line=a.round,
        )
        s = re.sub(r"Built clone: .*?Do not edit it\. ", "", s)
        if repo:  # before the verdict format part, so the last instruction stays the gate's
            s = s.replace("Post ONE comment.", repo + "Post ONE comment.", 1)
        if pair_text:
            s += "\n\n" + pair_text
        s += "\n\n" + cmap.rstrip("\n") + "\n\n" + USAGE_CARD + "\n"
        if extra:
            s += "\n\n## Appended for review\n\n" + extra
        path = os.path.join(out_dir(), f"rb-{key}-{a.pr}{a.suffix}.md")
        with open(path, "w") as f:
            f.write(s)
        print(path, "|", s.splitlines()[0][:80])


if __name__ == "__main__":
    main()
