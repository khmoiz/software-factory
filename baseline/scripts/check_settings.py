#!/usr/bin/env python3
"""Fail when the live required checks on the default branch differ from .github/settings.yml.

Reads only data a read-only GITHUB_TOKEN can see: `GET /repos/{repo}/branches/{branch}` (protection
summary with required check contexts). Force-push and delete settings need admin, so status.py checks them.
Usage: check_settings.py <owner/repo> [--branch main] [--settings .github/settings.yml]
"""

import argparse
import json
import re
import subprocess
import sys

try:
    import yaml  # PyYAML: the drift workflow installs it
except ImportError:
    yaml = None

REPO_RE = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")


def wanted(settings_text, branch):
    """(protected, sorted contexts) that settings.yml asks for on this branch."""
    data = yaml.safe_load(settings_text) or {}
    for b in data.get("branches") or []:
        if b.get("name") == branch:
            prot = b.get("protection") or {}
            return True, sorted((prot.get("required_status_checks") or {}).get("contexts") or [])
    return False, []


def live(branch_json):
    """(protected, sorted contexts) from the branches API response."""
    prot = branch_json.get("protection") or {}
    return bool(prot.get("enabled")), sorted((prot.get("required_status_checks") or {}).get("contexts") or [])


def diff(want, have):
    out = []
    if want[0] != have[0]:
        out.append(f"protected: settings.yml {want[0]}, live {have[0]}")
    if want[1] != have[1]:
        out.append(f"required checks: settings.yml {want[1]}, live {have[1]}")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("repo")
    ap.add_argument("--branch", default="main")
    ap.add_argument("--settings", default=".github/settings.yml")
    a = ap.parse_args(argv)
    if not REPO_RE.fullmatch(a.repo):
        sys.exit(f"bad repo name: {a.repo}")
    if yaml is None:
        sys.exit("PyYAML is missing: pip install pyyaml")
    try:
        text = open(a.settings, encoding="utf-8").read()
    except FileNotFoundError:
        sys.exit(f"{a.settings} not found")
    out = subprocess.run(["gh", "api", f"repos/{a.repo}/branches/{a.branch}"], capture_output=True, text=True)
    if out.returncode:
        sys.exit(f"gh api failed: {out.stderr.strip()}")
    problems = diff(wanted(text, a.branch), live(json.loads(out.stdout)))
    for p in problems:
        print(p)
    if problems:
        sys.exit(1)
    print("live settings match settings.yml")


if __name__ == "__main__":
    main()
