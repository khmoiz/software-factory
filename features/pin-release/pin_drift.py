"""Factory pin drift check and bump.

Every `khmoiz/software-factory` ref in a repo's .github/workflows is a sha pin:
- `uses: khmoiz/software-factory/...@<sha>`
- `ref: <sha>` in a checkout step whose `repository:` is khmoiz/software-factory.

Also `factory_ref = "<sha>"  # <tag>` in .github/local-checks.toml, when that file exists.

Check: exit 1 when two different factory shas exist, and print both.
Bump: set every factory pin to the new sha and its `# tag` comment to the new tag.
The bump also writes pr-report.yml again from baseline/workflows, because its triggers live in the caller file.
Repos: the registered repos that run a release, as a JSON list for pin-release.yml.
shortcut: regex scan, not a YAML parse; a ref split across lines is missed, so keep one ref per line.
"""

import argparse
import json
import os
import re
import sys
import tomllib

SHA = r"[0-9a-f]{40}"
USES = re.compile(r"khmoiz/software-factory/\S+@(" + SHA + r")")
REPO_LINE = re.compile(r"repository:\s*khmoiz/software-factory\s*$")
REF_LINE = re.compile(r"ref:\s*(" + SHA + r")")
SHA_IN_LINE = re.compile(SHA)
REPORT = "pr-report.yml"
REPORT_TEMPLATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "baseline", "workflows", REPORT)
REF_TOML = re.compile(r'^factory_ref = "(' + SHA + r')"[ \t]*(?:#.*)?$', re.M)


def workflow_files(repo):
    wf = os.path.join(repo, ".github", "workflows")
    if not os.path.isdir(wf):
        return []  # a private repo without Actions pins the factory in local-checks.toml only
    names = sorted(n for n in os.listdir(wf) if n.endswith((".yml", ".yaml")))
    return [os.path.join(wf, n) for n in names]


def local_checks(repo):
    p = os.path.join(repo, ".github", "local-checks.toml")
    return [p] if os.path.isfile(p) else []


def bump_ref_text(text, sha, tag):
    """Rewrite the local-checks.toml factory_ref line to sha and the tag comment."""
    return REF_TOML.sub(f'factory_ref = "{sha}"  # {tag}', text)


def pin_lines(lines):
    """Yield (index, sha) for each factory pin line."""
    pending = False
    for i, line in enumerate(lines):
        uses = USES.search(line)
        ref = REF_LINE.search(line)
        if uses:
            yield i, uses.group(1)
            pending = False
        elif REPO_LINE.search(line):
            pending = True
        elif pending and ref:
            yield i, ref.group(1)
            pending = False


def scan(repo):
    """Return [(path, line_no, sha)] for every factory pin in the repo."""
    found = []
    for path in workflow_files(repo):
        with open(path) as f:
            lines = f.read().splitlines()
        found += [(path, i + 1, sha) for i, sha in pin_lines(lines)]
    for path in local_checks(repo):
        with open(path) as f:
            text = f.read()
        found += [(path, text.count("\n", 0, m.start()) + 1, m.group(1)) for m in REF_TOML.finditer(text)]
    return found


def bump_text(text, sha, tag):
    """Rewrite every factory pin line in text to sha and the tag comment."""
    lines = text.splitlines(keepends=True)
    for i, _ in pin_lines([line.rstrip("\n") for line in lines]):
        line = SHA_IN_LINE.sub(sha, lines[i], count=1)
        if "#" in line:
            line = re.sub(r"#.*$", "# " + tag, line.rstrip("\n")) + "\n"
        lines[i] = line
    return "".join(lines)


def report_text(_old, sha, tag):
    """The report workflow of this release, pinned to sha."""
    with open(REPORT_TEMPLATE) as f:
        return bump_text(f.read(), sha, tag)


def released_repos(path):
    """Repos in projects.toml whose baseline is a release tag."""
    with open(path, "rb") as f:
        projects = tomllib.load(f)["project"]
    return [p["repo"] for p in projects if re.fullmatch(r"v\d+\.\d+\.\d+", p["baseline"])]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("repo", help="path of a checkout, or of projects.toml with --repos")
    p.add_argument("--repos", action="store_true")
    p.add_argument("--bump", action="store_true")
    p.add_argument("--sha")
    p.add_argument("--tag")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args(argv)

    if args.repos:
        print(json.dumps(released_repos(args.repo)))
        return 0

    if args.bump:
        targets = [
            (path, report_text if os.path.basename(path) == REPORT else bump_text) for path in workflow_files(args.repo)
        ]
        targets += [(path, bump_ref_text) for path in local_checks(args.repo)]
        for path, rewrite in targets:
            with open(path) as f:
                old = f.read()
            new = rewrite(old, args.sha, args.tag)
            if new != old:
                print(f"bump {path}: -> {args.sha} # {args.tag}")
                if not args.dry_run:
                    with open(path, "w") as f:
                        f.write(new)
        return 0

    pins = scan(args.repo)
    shas = sorted({sha for _, _, sha in pins})
    for path, line_no, sha in pins:
        print(f"{path}:{line_no}: {sha}")
    if len(shas) > 1:
        print("drift: two factory refs: " + " and ".join(shas))
        return 1
    print(f"ok: {len(pins)} factory pin(s) at {shas[0] if shas else 'none'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
