#!/usr/bin/env python3
"""Install the local-checks git hooks (pre-commit, pre-push) into the repo's hooks dir.

Usage: install.py [--repo PATH] [--ref TAG|SHA] [--force]
The hooks run the factory code pinned by --ref, cached in ~/.cache/software-factory/<sha>/.
Without --ref, the pin is factory_ref in .github/local-checks.toml. A pin change is a reviewed PR.
The hooks dir is core.hooksPath when set, else the common git dir's hooks, so every worktree shares them.
A hook that is not a local-checks stub stays in place unless --force is given.
"""

import argparse
import re
import shlex
import subprocess
import sys
import tomllib
from pathlib import Path

from run_checks import STAGES

MARK = "# local-checks: stub, managed by baseline/hooks/install.py"
REPO_URL = "https://github.com/khmoiz/software-factory"
CACHE = Path.home() / ".cache" / "software-factory"
PIN_FILE = ".github/local-checks.toml"
SHA = re.compile(r"[0-9a-f]{40}")


class InstallError(Exception):
    pass


EXTRA_ARGS = {
    "pre-push": ' "$1"',  # git passes the remote name to pre-push
    "post-checkout": ' "$1" "$2" "$3"',  # old sha, new sha, branch-switch flag
}


def stub(stage, run_path, ref, sha):
    extra = EXTRA_ARGS.get(stage, "")
    return f"#!/bin/sh\n{MARK}\n# factory ref {ref} = sha {sha}\nexec python3 {shlex.quote(str(run_path))} {stage}{extra}\n"


def hooks_dir(repo):
    proc = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "--git-common-dir"], capture_output=True, text=True, check=False
    )
    if proc.returncode != 0:
        raise InstallError(f"not a git repo: {repo}")
    common = (Path(repo) / proc.stdout.strip()).resolve()
    proc = subprocess.run(
        ["git", "-C", str(repo), "config", "--get", "core.hooksPath"], capture_output=True, text=True, check=False
    )
    if proc.returncode == 1:  # unset
        return common / "hooks"
    if proc.returncode != 0:
        raise InstallError(f"git config failed in {repo}: {proc.stderr.strip()}")
    path = Path(proc.stdout.strip()).expanduser()
    if not path.is_absolute():  # git resolves a relative hooksPath from the worktree top
        top = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=False
        )
        path = Path(top.stdout.strip()) / path
    return path


def pinned_ref(repo):
    top = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=False
    )
    path = Path(top.stdout.strip()) / PIN_FILE
    if not path.is_file():
        return None
    try:
        return tomllib.loads(path.read_text()).get("factory_ref")
    except tomllib.TOMLDecodeError as exc:
        raise InstallError(f"{path}: {exc}")


def resolve_ref(ref):
    """A 40-hex sha is taken as is. A tag or branch resolves through ls-remote, peeled tags first."""
    if SHA.fullmatch(ref):
        return ref
    proc = subprocess.run(["git", "ls-remote", REPO_URL, ref], capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise InstallError(f"git ls-remote {REPO_URL} {ref} failed: {proc.stderr.strip()}")
    found = {}
    for line in proc.stdout.splitlines():
        parts = line.split()
        if len(parts) == 2:
            found[parts[1]] = parts[0]
    for name in (f"refs/tags/{ref}^{{}}", f"refs/tags/{ref}", f"refs/heads/{ref}", ref):
        if name in found:
            return found[name]
    raise InstallError(f"ref {ref} not found in {REPO_URL}")


def ensure_checkout(sha):
    """Shallow-ish clone into the cache, once per sha. Returns the cached run_checks.py."""
    dest = CACHE / sha
    run_path = dest / "baseline" / "hooks" / "run_checks.py"
    if run_path.is_file():
        return run_path
    if dest.exists():
        raise InstallError(f"{dest} exists but is incomplete; delete it by hand and rerun")
    dest.parent.mkdir(parents=True, exist_ok=True)
    steps = [
        ["git", "clone", "-q", "--filter=blob:none", "--no-checkout", REPO_URL, str(dest)],
        ["git", "-C", str(dest), "checkout", "-q", sha],
    ]
    for argv in steps:
        proc = subprocess.run(argv, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise InstallError(f"{argv[1]} failed for {sha}: {proc.stderr.strip()}")
    if not run_path.is_file():
        raise InstallError(f"{sha} has no baseline/hooks/run_checks.py")
    return run_path


def install(repo, ref=None, force=False):
    ref = ref or pinned_ref(repo)
    if not ref:
        raise InstallError(f"no ref: pass --ref or set factory_ref in {PIN_FILE}")
    hooks = hooks_dir(repo)
    for stage in STAGES:
        path = hooks / stage
        if path.exists() and MARK not in path.read_text(errors="replace") and not force:
            raise InstallError(f"{path} exists and is not a local-checks stub; rerun with --force to replace it")
    sha = resolve_ref(ref)
    run_path = ensure_checkout(sha)
    hooks.mkdir(parents=True, exist_ok=True)
    written = []
    for stage in STAGES:
        path = hooks / stage
        path.write_text(stub(stage, run_path, ref, sha))
        path.chmod(0o755)
        written.append(path)
    return written


def main(argv=None):
    ap = argparse.ArgumentParser(description="Install the local-checks git hooks, pinned to a factory ref.")
    ap.add_argument("--repo", default=".", help="any worktree of the repo (default: current directory)")
    ap.add_argument("--ref", help=f"factory tag or 40-hex sha (default: factory_ref in {PIN_FILE})")
    ap.add_argument("--force", action="store_true", help="replace hooks that are not local-checks stubs")
    args = ap.parse_args(argv)
    try:
        for path in install(args.repo, args.ref, args.force):
            print(f"wrote {path}")
    except InstallError as exc:
        print(f"install: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
