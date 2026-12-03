#!/usr/bin/env python3
"""Install the local-checks git hooks (pre-commit, pre-push) into the repo's common git dir.

Usage: install.py [--repo PATH] [--force]
Hooks go in the common git dir, so every worktree of the repo shares them.
A hook that is not a local-checks stub stays in place unless --force is given.
"""

import argparse
import os
import shlex
import subprocess
import sys
from pathlib import Path

from run_checks import STAGES

MARK = "# local-checks: stub, managed by baseline/hooks/install.py"
RUN = Path(__file__).resolve().parent / "run_checks.py"


class InstallError(Exception):
    pass


def stub(stage, run_path):
    extra = ' "$1"' if stage == "pre-push" else ""  # git passes the remote name to pre-push
    return f"#!/bin/sh\n{MARK}\nexec python3 {shlex.quote(str(run_path))} {stage}{extra}\n"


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


def install(repo, force=False, run_path=RUN):
    hooks = hooks_dir(repo)
    for stage in STAGES:
        path = hooks / stage
        if path.exists() and MARK not in path.read_text(errors="replace") and not force:
            raise InstallError(f"{path} exists and is not a local-checks stub; rerun with --force to replace it")
    hooks.mkdir(parents=True, exist_ok=True)
    written = []
    for stage in STAGES:
        path = hooks / stage
        path.write_text(stub(stage, run_path))
        os.chmod(path, 0o755)
        written.append(path)
    return written


def main(argv=None):
    ap = argparse.ArgumentParser(description="Install the local-checks git hooks.")
    ap.add_argument("--repo", default=".", help="any worktree of the repo (default: current directory)")
    ap.add_argument("--force", action="store_true", help="replace hooks that are not local-checks stubs")
    args = ap.parse_args(argv)
    try:
        for path in install(args.repo, args.force):
            print(f"wrote {path}")
    except InstallError as exc:
        print(f"install: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
