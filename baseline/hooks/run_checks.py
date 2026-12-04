#!/usr/bin/env python3
"""Run the repo's local checks for one git stage. On pre-push, post the local/checks commit status.

Usage: run_checks.py pre-commit | pre-push [REMOTE] [--triage PATH]
Reads .github/local-checks.toml. pre-push reads the pushed refs from stdin, as git passes them.
Stdlib only. Argv lists only: no shell.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
import tomllib

CONFIG = ".github/local-checks.toml"
RULES = ".github/review-rules.toml"
# The installer caches the whole factory at one sha, so triage.py sits next to this file's checkout.
TRIAGE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", "agent-review-gate", "scripts", "triage.py"
)
STAGES = ("pre-commit", "pre-push")
LEVELS = ("S0", "S1", "S2", "S3", "S4")
ALL_LEVELS = ("S3", "S4")
CONTEXT = "local/checks"
ZERO_SHA = re.compile(r"0+")
GH_REPO = re.compile(r"github\.com[:/]([^/\s]+/[^/\s]+?)(?:\.git)?/?$")
SELF = os.path.abspath(__file__)
ATTEMPTS = 10
RETRY_SECS = 3


class HookError(Exception):
    pass


def glob_re(pattern):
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


def path_matches(path, pattern):
    """A pattern with no slash matches the file name at any depth, like .gitignore."""
    target = path if "/" in pattern else path.rsplit("/", 1)[-1]
    return glob_re(pattern).fullmatch(target) is not None


def load_checks(path):
    with open(path, "rb") as fh:
        data = tomllib.load(fh)
    checks = data.get("checks")
    if not isinstance(checks, list) or not checks:
        raise HookError(f"{path}: needs a non-empty [[checks]] list")
    for i, c in enumerate(checks):
        where = f"{path}: checks[{i}]"
        if not isinstance(c, dict):
            raise HookError(f"{where}: must be a table")
        if not isinstance(c.get("name"), str) or not c["name"]:
            raise HookError(f"{where}: name must be a non-empty string")
        run = c.get("run")
        if not isinstance(run, list) or not run or not all(isinstance(a, str) and a for a in run):
            raise HookError(f"{where}: run must be a non-empty list of strings (argv, no shell)")
        paths = c.get("paths")
        if not isinstance(paths, list) or not paths or not all(isinstance(p, str) for p in paths):
            raise HookError(f"{where}: paths must be a non-empty list of globs")
        if c.get("stage") not in STAGES:
            raise HookError(f"{where}: stage must be pre-commit or pre-push")
        if "min_level" in c and c["min_level"] not in LEVELS:
            raise HookError(f"{where}: min_level must be one of {', '.join(LEVELS)}")
    return checks


def select(checks, stage, files, level):
    """Stage filter first. S3 and S4 take every check of the stage. Otherwise a check runs when its
    paths match, or when the PR level is at or above its `min_level` (e.g. tests at S1, render at S2)."""
    picked = [c for c in checks if c["stage"] == stage]
    if level in ALL_LEVELS:
        return picked
    rank = LEVELS.index(level) if level in LEVELS else -1
    return [
        c
        for c in picked
        if any(path_matches(f, p) for f in files for p in c["paths"])
        or ("min_level" in c and rank >= LEVELS.index(c["min_level"]))
    ]


def check_env():
    """The hook's env without GIT_*: git exports GIT_DIR to hooks, and a check that runs git in a temp repo
    would then change this repo (a test once set core.bare=true on the main checkout)."""
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def expand_argv(argv, files):
    """`{factory}` in an arg is the factory checkout root; an arg that is `{files}` becomes the matched files
    that still exist (a deleted file would make the tool fail). A name that starts with "-" gets "./",
    so no tool reads it as an option. No shell is involved."""
    factory = os.path.abspath(os.path.join(os.path.dirname(SELF), "..", ".."))
    out = []
    for arg in argv:
        if arg == "{files}":
            out.extend(("./" + f if f.startswith("-") else f) for f in files if os.path.isfile(f))
        else:
            out.append(arg.replace("{factory}", factory))
    return out


def run_check(check, runner=None, files=()):
    runner = runner or subprocess.run
    start = time.monotonic()
    argv = expand_argv(check["run"], files)
    if "{files}" in check["run"] and not any(os.path.isfile(f) for f in files):
        return True, time.monotonic() - start, "no files to check"  # a file-list tool with no args would read stdin
    try:
        proc = runner(argv, capture_output=True, text=True, check=False, env=check_env())
    except OSError as exc:
        return False, time.monotonic() - start, f"cannot start {check['run'][0]}: {exc}"
    detail = "" if proc.returncode == 0 else (proc.stdout + proc.stderr)[-2000:]
    return proc.returncode == 0, time.monotonic() - start, detail


def git(*args):
    proc = subprocess.run(["git", *args], capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise HookError(f"git {args[0]} failed: {proc.stderr.strip()}")
    return proc.stdout


def parse_pushed(lines):
    """Each line: '<local ref> <local sha> <remote ref> <remote sha>'. Deletions are skipped."""
    out = []
    for line in lines:
        parts = line.split()
        if len(parts) != 4 or ZERO_SHA.fullmatch(parts[1]):
            continue
        out.append((parts[1], parts[2], parts[3]))
    return out


def default_branch(remote):
    try:
        return git("symbolic-ref", "--short", f"refs/remotes/{remote}/HEAD").strip()
    except HookError:
        return f"{remote}/main"  # shortcut: origin/HEAD unset, assume main; upgrade to ls-remote --symref if this bites


def diff_base(remote, local_sha, remote_sha):
    """Diff base for one pushed ref: the remote sha git passes on stdin; for a new branch, the merge-base with the default branch."""
    if not ZERO_SHA.fullmatch(remote_sha):
        return remote_sha
    return git("merge-base", default_branch(remote), local_sha).strip()


def triage_level(base, triage_path):
    """Gate severity for a diff base. Any failure returns S4: the run then covers every check."""
    try:
        proc = subprocess.run(
            [sys.executable, triage_path, "--base", base, "--rules", RULES, "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0:
            return json.loads(proc.stdout)["level"]
        reason = proc.stderr.strip()
    except (OSError, ValueError, KeyError) as exc:
        reason = str(exc)
    print(f"severity: triage failed for {base} ({reason or 'no output'}); running all checks")
    return "S4"


def remote_repo(remote):
    url = git("remote", "get-url", remote).strip()
    m = GH_REPO.search(url)
    if not m:
        raise HookError(f"remote {remote} is not a GitHub repo: {url}")
    return m.group(1)


def post_status(repo, sha, state, description):
    """Bounded retry for the push race: pre-push runs before GitHub has the commit.
    Not polling: at most ATTEMPTS tries, and only on 422 'No commit found'. If it never lands,
    the missing status blocks the merge gate, which is the safe default."""
    argv = [
        "gh",
        "api",
        f"repos/{repo}/statuses/{sha}",
        "-f",
        f"state={state}",
        "-f",
        f"context={CONTEXT}",
        "-f",
        f"description={description}",
    ]
    for n in range(1, ATTEMPTS + 1):
        try:
            proc = subprocess.run(argv, capture_output=True, text=True, check=False)
        except OSError as exc:
            raise HookError(f"gh cannot run: {exc}")
        if proc.returncode == 0:
            print(f"attempt {n}: status {CONTEXT} {state} posted for {sha[:12]}")
            return
        err = proc.stderr.strip()
        if "HTTP 422" not in err or "No commit found" not in err:
            print(f"attempt {n}: status post failed for {sha[:12]}")
            raise HookError(f"status post failed for {sha[:12]}: {err}")
        print(f"attempt {n}: commit {sha[:12]} not on GitHub yet, retrying")
        if n < ATTEMPTS:
            time.sleep(RETRY_SECS)
    raise HookError(f"status post gave up after {ATTEMPTS} attempts for {sha[:12]}: commit never reached GitHub")


def post_status_main(args):
    sys.stdout.reconfigure(line_buffering=True)
    repo, sha, state, description = args
    try:
        post_status(repo, sha, state, description)
    except HookError as exc:
        print(f"local checks: {exc}")
        return 1
    return 0


def gh_ready():
    """Checked in the parent before any poster spawns: without gh the status can never post."""
    try:
        proc = subprocess.run(["gh", "auth", "status"], capture_output=True, text=True, check=False)
    except OSError:
        return "gh is not installed; install gh and run gh auth login"
    if proc.returncode != 0:
        return "gh is not logged in; run gh auth login"
    return None


def spawn_poster(repo, sha, state, description, log):
    """Detached child: the push goes on, the status lands once GitHub has the commit."""
    with open(log, "ab") as fh:
        subprocess.Popen(
            [sys.executable, SELF, "post-status", repo, sha, state, description],
            stdin=subprocess.DEVNULL,
            stdout=fh,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    print(f"status {CONTEXT} {state} queued for {sha[:12]} (log: {log})")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["post-status"]:
        return post_status_main(argv[1:])
    ap = argparse.ArgumentParser(description="Run local checks for one git stage.")
    ap.add_argument("stage", choices=STAGES)
    ap.add_argument("remote", nargs="?", default="origin")
    ap.add_argument(
        "--triage", default=TRIAGE, help="path to triage.py (default: the factory copy next to this script)"
    )
    args = ap.parse_args(argv)
    try:
        root = git("rev-parse", "--show-toplevel").strip()
        os.chdir(root)
        if not os.path.isfile(CONFIG):
            print(f"local checks: no {CONFIG}; nothing to run")
            return 0
        checks = load_checks(CONFIG)
        pushes = []
        level = None
        if args.stage == "pre-commit":
            files = [f for f in git("diff", "--cached", "--name-only", "--no-renames", "-z").split("\0") if f]
        else:
            pushes = parse_pushed(sys.stdin.read().splitlines())
            if not pushes:
                print("local checks: nothing pushed (deletion only)")
                return 0
            problem = gh_ready()
            if problem:
                print(f"local checks: {problem}; push blocked")
                return 1
            files = set()
            levels = []
            for local_sha, _, remote_sha in pushes:
                base = diff_base(args.remote, local_sha, remote_sha)
                files.update(git("diff", "--name-only", "--no-renames", f"{base}...{local_sha}").splitlines())
                if os.path.isfile(RULES):
                    levels.append(triage_level(base, os.path.join(root, args.triage)))
            level = "S4" if any(lv in ALL_LEVELS for lv in levels) else (levels[0] if levels else None)
            files = sorted(files)
        selected = select(checks, args.stage, files, level)
        if level in ALL_LEVELS:
            print(f"severity {level}: running all {args.stage} checks")
    except HookError as exc:
        print(f"local checks: {exc}")
        return 1

    failed = 0
    for check in selected:
        matched = [f for f in files if any(path_matches(f, p) for p in check["paths"])]
        ok, secs, detail = run_check(check, files=matched)
        print(f"{'PASS' if ok else 'FAIL'} {check['name']} {secs:.2f}s")
        if not ok:
            failed += 1
            print(detail.rstrip())
    passed = len(selected) - failed
    summary = f"{passed} passed, {failed} failed"
    print(summary)

    if args.stage == "pre-push":
        state = "failure" if failed else "success"
        try:
            repo = remote_repo(args.remote)
            log = os.path.join(
                git("rev-parse", "--path-format=absolute", "--git-common-dir").strip(), "local-checks.log"
            )
            for local_sha, _, _ in pushes:
                spawn_poster(repo, local_sha, state, summary, log)
        except HookError as exc:
            print(f"local checks: {exc}")
            return 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
