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


def rank(level):
    return int(level[1:])


def validate_rules(data):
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


def triage(files, rules, base=None):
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
        "reviewers": spec["reviewers"],
        "qa": spec["qa"],
        "models": spec["models"],
    }


def build_result(pr, base, files, rules):
    """Triage result plus the PR number and base ref (None for --base runs)."""
    return {"pr": pr, "base": base, "areas": pr_report.area_table(rules), **triage(files, rules, base)}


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
            files = changed_paths(pr_report.gh_list(f"repos/{args.repo}/pulls/{args.pr}/files"))
        else:
            base = args.base
            files = git_changed(base)
        result = build_result(args.pr, base, files, rules)
        if args.label:
            apply_label(args.repo, args.pr, result["level"], rules)
    except pr_report.GhError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2) if args.json else render(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
