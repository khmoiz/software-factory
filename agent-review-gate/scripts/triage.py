#!/usr/bin/env python3
"""Severity triage: map changed paths to a review level (S0 to S4).

Usage:
  python3 agent-review-gate/scripts/triage.py <pr> [--repo OWNER/NAME] [--rules PATH] [--json] [--label]
  python3 agent-review-gate/scripts/triage.py --base <ref> [--rules PATH] [--json]

Rules: --rules PATH, else env REVIEW_RULES, else .github/review-rules.toml in the
current directory (the calling repo). Each changed file takes the highest level whose
globs match it; unmatched files take `default`. The PR takes the highest file level.
A PR into a `release_base` glob (release/*) takes the top level. --label sets one sev:S0..sev:S4
label on the PR and removes the other sev labels. Python stdlib only; GitHub access
goes through pr_report.gh_api (argv list, no shell).
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tomllib
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import pr_report  # noqa: E402  (reuses gh_api, gh_list, validate_pr)

LEVEL_RE = re.compile(r"S[0-4]")
LABEL_COLOR = "ededed"
SMALL_ROLES = ["security", "alignment"]
SMALL_MODELS = {"security": "opus", "alignment": "haiku"}
# A PR that changes these files is never small: it could edit the gate that reads its own rules.
NEVER_SMALL = {"triage.py", "review-rules.toml", "local-checks.toml"}


SUBJECT_TICKET_RE = re.compile(r"\(#(\d+)\)")
LOCK_FILES = ("*.lock", "package-lock.json", "go.sum")


def size_unmet(data, rules):
    """Pure: one line per size limit the PR breaks. Limits come from the rules file `[size]` table."""
    size = (rules or {}).get("size", {})
    max_lines, max_commits = size.get("code_lines", 3500), size.get("commits", 30)
    content = [glob_re(g) for g in size.get("content", [])]
    lock = [glob_re(g) for g in LOCK_FILES]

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


def rank(level):
    return int(level[1:])


def validate_small(small):
    """Normalize the optional [small_diff] table; None when absent (feature off)."""
    if small is None:
        return None
    max_lines = small.get("max_lines", 10)
    if isinstance(max_lines, bool) or not isinstance(max_lines, int) or max_lines < 0:
        raise ValueError("small_diff.max_lines must be a non-negative integer")
    reviewers = small.get("reviewers", SMALL_ROLES)
    if not reviewers or not all(isinstance(r, str) for r in reviewers):
        raise ValueError("small_diff.reviewers must be a non-empty list of role names")
    models = small.get("models", {r: SMALL_MODELS.get(r) for r in reviewers})
    if set(models) != set(reviewers) or None in models.values():
        raise ValueError("small_diff: models must name exactly the reviewers")
    return {"max_lines": max_lines, "reviewers": list(reviewers), "models": dict(models)}


def validate_rules(data):
    data["small_diff"] = validate_small(data.get("small_diff"))
    levels = data["levels"]
    if data["default"] not in levels:
        raise ValueError("default level is not defined")
    for name, spec in levels.items():
        if not LEVEL_RE.fullmatch(name):
            raise ValueError(f"bad level name: {name}")
        for key in ("paths", "reviewers", "qa", "models"):
            if key not in spec:
                raise ValueError(f"level {name} lacks {key}")
        if set(spec["models"]) != set(spec["reviewers"]):
            raise ValueError(f"level {name}: models must name exactly the reviewers")
    for area, rx in data.get("areas", {}).items():
        if not isinstance(rx, str):
            raise ValueError(f"area {area}: pattern must be a string")
        re.compile(rx)
    return data


def load_rules(path):
    with open(path, "rb") as fh:
        return validate_rules(tomllib.load(fh))


def glob_re(pattern):
    """Compile a path glob: `**/` = any dirs, `**` = anything, `*` = within one dir."""
    out = []
    i = 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out))


def match_file(path, rules):
    """Return (level, glob) for the highest level whose glob matches; (default, None) otherwise."""
    levels = rules["levels"]
    for name in sorted(levels, key=rank, reverse=True):
        for pattern in levels[name]["paths"]:
            if glob_re(pattern).fullmatch(path):
                return name, pattern
    return rules["default"], None


def file_level(path, rules):
    return match_file(path, rules)[0]


def is_release_base(base, pattern):
    ref = base[len("origin/") :] if base.startswith("origin/") else base
    return glob_re(pattern).fullmatch(ref) is not None


def is_small(files, lines, rules, base=None):
    """True when the diff is at most max_lines and touches no rules or triage file, on a non-release base."""
    small = rules["small_diff"]
    if small is None or not files or lines is None or lines > small["max_lines"]:
        return False
    if base is not None and is_release_base(base, rules["release_base"]):
        return False
    return not any(os.path.basename(f) in NEVER_SMALL for f in files)


def triage(files, rules, base=None, lines=None):
    levels = rules["levels"]
    by_level = {name: [] for name in levels}
    matched = {path: match_file(path, rules) for path in files}
    for path in files:
        by_level[matched[path][0]].append(path)
    if base is not None and is_release_base(base, rules["release_base"]):
        level = max(levels, key=rank)
        reason = {"file": None, "glob": rules["release_base"]}
    elif files:
        top = min(sorted(files), key=lambda f: -rank(matched[f][0]))
        level = matched[top][0]
        reason = {"file": top, "glob": matched[top][1]}
    else:
        level = rules["default"]
        reason = {"file": None, "glob": None}
    spec = levels[level]
    small = is_small(files, lines, rules, base)
    if small:
        roles = rules["small_diff"]["reviewers"]
        models = {role: rules["small_diff"]["models"][role] for role in roles}
    else:
        roles, models = spec["reviewers"], spec["models"]
    matched_levels = [
        {
            "level": name,
            "name": levels[name]["name"],
            "means": pr_report.level_meaning(rules, name),
            "reviewers": levels[name]["reviewers"],
            "qa": levels[name]["qa"],
            "models": levels[name]["models"],
        }
        for name in sorted(levels, key=rank, reverse=True)
        if by_level[name]
    ]
    return {
        "level": level,
        "name": spec["name"],
        "means": pr_report.level_meaning(rules, level),
        "reason": reason,
        "files": {k: sorted(v) for k, v in sorted(by_level.items()) if v},
        "matched_levels": matched_levels,
        "reviewers": roles,
        "qa": spec["qa"],
        "models": models,
        "small_diff": small,
        "changed_lines": lines,
    }


def build_result(pr, base, files, rules, lines=None):
    """Triage result plus the PR number and base ref (None for --base runs)."""
    return {"pr": pr, "base": base, "areas": pr_report.area_table(rules), **triage(files, rules, base, lines)}


def render(result):
    lines = [f"{result['level']} {result['name']}"]
    reason = result["reason"]
    if reason["file"] is not None and reason["glob"] is not None:
        lines.append(f"Reason: {reason['file']} matched {reason['glob']}")
    elif reason["file"] is not None:
        lines.append(f"Reason: {reason['file']} (no rule, default level)")
    elif reason["glob"] is not None:
        lines.append(f"Reason: release base matched {reason['glob']}")
    else:
        lines.append("Reason: no changed files, default level")
    if result["small_diff"]:
        lines.append(f"Small diff: {result['changed_lines']} changed lines, small_diff roles")
    lines.append("")
    lines.append("Matched files:")
    if result["files"]:
        for level, paths in result["files"].items():
            lines += [f"  {level}: {p}" for p in paths]
    else:
        lines.append("  none")
    lines += ["", "Roles and models:"]
    lines += [f"  {role}: {result['models'][role]}" for role in result["reviewers"]]
    lines.append("QA: " + ", ".join(result["qa"]))
    return "\n".join(lines)


def apply_label(repo, pr, level, rules):
    want = f"sev:{level}"
    names = {lb["name"] for lb in pr_report.gh_list(f"repos/{repo}/labels")}
    for lv in sorted(rules["levels"], key=rank):
        label = f"sev:{lv}"
        if label not in names:
            pr_report.gh_api(
                f"repos/{repo}/labels",
                method="POST",
                body={"name": label, "color": LABEL_COLOR, "description": rules["levels"][lv]["name"]},
            )
    current = [lb["name"] for lb in pr_report.gh_list(f"repos/{repo}/issues/{pr}/labels")]
    for name in current:
        if name.startswith("sev:") and name != want:
            pr_report.gh_api(f"repos/{repo}/issues/{pr}/labels/{urllib.parse.quote(name, safe='')}", method="DELETE")
    if want not in current:
        pr_report.gh_api(f"repos/{repo}/issues/{pr}/labels", method="POST", body={"labels": [want]})


def git_changed(base):
    proc = subprocess.run(
        ["git", "diff", "--name-only", "--no-renames", f"{base}...HEAD"], capture_output=True, text=True, check=False
    )
    if proc.returncode != 0:
        raise pr_report.GhError(f"git diff failed: {proc.stderr.strip()}")
    return [ln for ln in proc.stdout.splitlines() if ln]


def git_lines(base):
    """Added plus deleted lines; binary files (numstat '-') count as 0."""
    proc = subprocess.run(
        ["git", "diff", "--numstat", "--no-renames", f"{base}...HEAD"], capture_output=True, text=True, check=False
    )
    if proc.returncode != 0:
        raise pr_report.GhError(f"git diff failed: {proc.stderr.strip()}")
    total = 0
    for ln in proc.stdout.splitlines():
        add, dele, _ = ln.split("\t", 2)
        if add != "-":
            total += int(add) + int(dele)
    return total


def changed_lines(file_items):
    return sum(int(item.get("additions", 0)) + int(item.get("deletions", 0)) for item in file_items)


def changed_paths(file_items):
    """Every path a PR touches: the new name, and the old name for renames."""
    out = []
    for item in file_items:
        out.append(item["filename"])
        if item.get("previous_filename"):
            out.append(item["previous_filename"])
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("pr", nargs="?", type=pr_report.validate_pr)
    ap.add_argument("--base", help="git ref to diff against (no PR)")
    ap.add_argument(
        "--repo", default=os.environ.get("GITHUB_REPOSITORY"), help="OWNER/NAME (default: GITHUB_REPOSITORY)"
    )
    ap.add_argument("--rules", default=None, help="rules file (default: REVIEW_RULES or .github/review-rules.toml)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--label", action="store_true", help="set the sev:S* label on the PR")
    args = ap.parse_args(argv)
    if bool(args.pr) == bool(args.base):
        ap.error("give exactly one of <pr> or --base")
    if args.base and (args.base.startswith("-") or args.label):
        ap.error("--base takes a ref only (no leading '-', no --label)")
    if args.pr and not pr_report.REPO_RE.fullmatch(args.repo or ""):
        ap.error("pass --repo OWNER/NAME (GITHUB_REPOSITORY is not set)")
    rules_path = args.rules or pr_report.default_rules_path()
    if not os.path.isfile(rules_path):
        ap.error(f"rules file not found: {rules_path}")
    rules = load_rules(rules_path)
    try:
        if args.pr:
            base = json.loads(pr_report.gh_api(f"repos/{args.repo}/pulls/{args.pr}"))["base"]["ref"]
            items = pr_report.gh_list(f"repos/{args.repo}/pulls/{args.pr}/files")
            files, lines = changed_paths(items), changed_lines(items)
        else:
            base = args.base
            files, lines = git_changed(base), git_lines(base)
        result = build_result(args.pr, base, files, rules, lines)
        if args.label:
            apply_label(args.repo, args.pr, result["level"], rules)
    except pr_report.GhError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2) if args.json else render(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
