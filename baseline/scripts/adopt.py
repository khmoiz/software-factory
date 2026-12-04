#!/usr/bin/env python3
"""Adopt the environment baseline into one repo. Opens one PR. Never pushes to the target's main.

Usage: adopt.py <owner/repo> [--lang rust,python] [--dry-run]
"""

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

FACTORY = "khmoiz/software-factory"
BRANCH = "chore/adopt-baseline"
PLACEHOLDER_SHA = "0" * 40  # caller templates carry this; replaced with the latest release sha
REPO_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}")
SHA_RE = re.compile(r"[0-9a-f]{40}")
TAG_RE = re.compile(r"v\d+\.\d+\.\d+")
MARK_RE = re.compile(r"# \[(/?)(\w+)\]")  # dependabot language blocks: "# [rust]" ... "# [/rust]"
HERE = Path(__file__).resolve().parent.parent  # the baseline/ folder
TITLE = "chore: adopt environment baseline"
BODY = (
    "Adds the environment baseline from khmoiz/software-factory/baseline:\n"
    "- mise.toml, .github/dependabot.yml, .github/settings.yml, .github/pull_request_template.md\n"
    "- caller workflows pinned to the latest software-factory release (sha and tag comment)\n"
    "- PR view callers (pr-report, triage) and a starter .github/review-rules.toml when none exists\n"
    "- language pins for the chosen --lang values\n"
    "Existing files are not overwritten. Review before merge."
)
LANG_FILES = {
    "rust": [("templates/rust-toolchain.toml", "rust-toolchain.toml")],
    "python": [("templates/.python-version", ".python-version")],
}


def validate_repo(name):
    owner_repo = name.split("/")
    if not REPO_RE.fullmatch(name) or owner_repo[-1] in (".", ".."):
        raise ValueError(f"invalid repo name: {name!r} (expected owner/repo)")
    return name


def parse_langs(value):
    """--lang value: comma list from LANG_FILES. Empty string means no language files."""
    langs = value.split(",") if value else []
    bad = [lang for lang in langs if lang not in LANG_FILES]
    if bad:
        raise argparse.ArgumentTypeError(f"unknown --lang {','.join(bad)}; choose from {', '.join(LANG_FILES)}")
    return langs


def file_map(langs):
    """Pairs of (source under baseline/, destination in the target repo)."""
    pairs = [
        ("templates/mise.toml", "mise.toml"),
        ("templates/dependabot.yml", ".github/dependabot.yml"),
        ("templates/settings.yml", ".github/settings.yml"),
        ("templates/pull_request_template.md", ".github/pull_request_template.md"),
        ("../agent-review-gate/examples/review-rules.toml", ".github/review-rules.toml"),  # starter; kept if present
    ]
    for lang in langs:
        pairs += LANG_FILES[lang]
    for src in sorted((HERE / "workflows").glob("*.yml")):
        pairs.append((f"workflows/{src.name}", f".github/workflows/{src.name}"))
    return pairs


def keep_langs(text, langs):
    """Keep lines outside language blocks, and lines inside blocks for chosen langs. Drops the markers."""
    out, name = [], None
    for line in text.splitlines(keepends=True):
        mark = MARK_RE.fullmatch(line.strip())
        if mark and mark.group(1):
            name = None
        elif mark:
            name = mark.group(2)
        elif name is None or name in langs:
            out.append(line)
    return "".join(out)


def settings_check(text, private):
    """Private repos on the free plan have no branch protection, so their drift job skips the settings check."""
    return text.replace("check_settings: true", "check_settings: false") if private else text


def pin_text(text, sha, tag):
    """Replace the placeholder sha, and any comment after it, with the sha and a `# vX.Y.Z` tag comment (pinact needs it)."""
    return re.sub(rf"{PLACEHOLDER_SHA}(?:[ \t]*#[^\n]*)?", f"{sha}  # {tag}", text)


def sh(cmd, cwd=None):
    return subprocess.run(cmd, cwd=cwd, check=True, text=True, capture_output=True).stdout.strip()


def adopt(repo, dry_run, langs=()):
    validate_repo(repo)
    pairs = file_map(langs)
    if dry_run:
        print(f"dry run for {repo}: no clone, no push")
        for _, dest in pairs:
            print(f"  {dest}")
        return 0

    # pin the latest release, so the sha and its `# vX.Y.Z` comment always match
    tag = sh(["gh", "api", f"repos/{FACTORY}/releases/latest", "--jq", ".tag_name"])
    if not TAG_RE.fullmatch(tag):
        raise RuntimeError(f"could not resolve the software-factory release tag: {tag!r}")
    sha = sh(["gh", "api", f"repos/{FACTORY}/commits/{tag}", "--jq", ".sha"])
    if not SHA_RE.fullmatch(sha):
        raise RuntimeError(f"could not resolve the software-factory sha for {tag}")

    private = sh(["gh", "repo", "view", repo, "--json", "isPrivate", "--jq", ".isPrivate"]) == "true"

    work = Path(tempfile.mkdtemp(prefix="adopt-"))
    try:
        clone = work / "repo"
        sh(["gh", "repo", "clone", repo, str(clone)])
        if sh(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=clone) != "main":
            raise RuntimeError("target clone is not on main; stop")
        sh(["git", "switch", "-c", BRANCH], cwd=clone)

        added = []
        for src, dest in pairs:
            out = clone / dest
            if out.exists():
                print(f"skip (exists): {dest}")
                continue
            out.parent.mkdir(parents=True, exist_ok=True)
            text = (HERE / src).read_text()
            if dest == ".github/dependabot.yml":
                text = keep_langs(text, langs)
            if dest == ".github/workflows/drift.yml":
                text = settings_check(text, private)
            out.write_text(pin_text(text, sha, tag))
            added.append(dest)
        if not added:
            print("nothing to add; no PR")
            return 0

        sh(["git", "add", "--", *added], cwd=clone)
        sh(["git", "commit", "-m", TITLE], cwd=clone)
        sh(["git", "push", "-u", "origin", BRANCH], cwd=clone)
        url = sh(
            ["gh", "pr", "create", "-R", repo, "--base", "main", "--head", BRANCH, "--title", TITLE, "--body", BODY],
            cwd=clone,
        )
        print(url)
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("repo", help="owner/repo")
    parser.add_argument(
        "--lang", type=parse_langs, default=[], help="comma list: rust, python. Copies that language's pins only"
    )
    parser.add_argument("--dry-run", action="store_true", help="print the file list only")
    args = parser.parse_args(argv)
    try:
        return adopt(args.repo, args.dry_run, args.lang)
    except (ValueError, RuntimeError) as err:
        print(f"error: {err}", file=sys.stderr)
    except subprocess.CalledProcessError as err:
        print(f"error: {' '.join(err.cmd[:3])} failed: {err.stderr.strip()}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
