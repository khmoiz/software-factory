#!/usr/bin/env python3
"""Run the repo's local checks for one git stage. On pre-push, post the local/checks commit status.

Usage: run_checks.py pre-commit | pre-push [REMOTE] [--triage PATH]
       run_checks.py post-commit | post-merge | post-checkout OLD NEW FLAG | post-rewrite (pairs on stdin)
Reads .github/local-checks.toml. pre-push reads the pushed refs from stdin, as git passes them.
Post stages refresh in the background: the hook returns at once, and jobs log to <git-dir>/refresh.log.
Stdlib only. Argv lists only: no shell.
"""

import argparse
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import time
import tomllib

from base_index import base_index_age_ok  # shared with preflight.py; the installer pins the whole checkout

CONFIG = ".github/local-checks.toml"
RULES = ".github/review-rules.toml"
# The installer caches the whole factory at one sha, so triage.py sits next to this file's checkout.
TRIAGE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", "agent-review-gate", "scripts", "triage.py"
)
REFRESH_STAGES = ("post-commit", "post-merge", "post-checkout", "post-rewrite")
STAGES = ("pre-commit", "pre-push", *REFRESH_STAGES)
# Every client-side hook git knows (githooks(5)). A stage from this list that this runner does not run yet is skipped,
# so a newer config does not break an older runner. Any other stage name is a typo and fails loudly.
GIT_HOOKS = (
    "applypatch-msg",
    "pre-applypatch",
    "post-applypatch",
    "pre-commit",
    "pre-merge-commit",
    "prepare-commit-msg",
    "commit-msg",
    "post-commit",
    "pre-rebase",
    "post-checkout",
    "post-merge",
    "pre-push",
    "pre-auto-gc",
    "post-rewrite",
    "sendemail-validate",
    "fsmonitor-watchman",
    "post-index-change",
    "reference-transaction",
)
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
        if not isinstance(c.get("stage"), str):
            raise HookError(f"{where}: stage must be a string")
        if c["stage"] not in GIT_HOOKS:
            raise HookError(f"{where}: stage {c['stage']} is not a git hook name")
        if "min_level" in c and c["min_level"] not in LEVELS:
            raise HookError(f"{where}: min_level must be one of {', '.join(LEVELS)}")
        if "refs" in c and (
            c.get("stage") != "pre-push"
            or not isinstance(c["refs"], list)
            or not c["refs"]
            or not all(isinstance(r, str) for r in c["refs"])
        ):
            raise HookError(f"{where}: refs needs stage pre-push and a non-empty list of ref globs")
        if c["stage"] not in STAGES:
            print(f"skip {c['name']}: stage {c['stage']} is newer than this runner", file=sys.stderr)
    return [c for c in checks if c["stage"] in STAGES]


def select(checks, stage, files, level):
    """Stage filter first. S3 and S4 take every check of the stage. Otherwise a check runs when its
    paths match, or when the PR level is at or above its `min_level` (e.g. tests at S1, render at S2).
    Checks with `refs` are not here: they are ref jobs, see spawn_ref_jobs."""
    picked = [c for c in checks if c["stage"] == stage and "refs" not in c]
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
    would then change this repo (a test once set core.bare=true on the main checkout).
    No PYTHONPATH: a shell's foreign site-packages (another Python's binary modules) breaks the check's python3."""
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "PYTHONPATH"}


def stub_warning(stage):
    """One warning line when the installed hook stub pins a factory sha other than factory_ref. Never fails."""
    with open(CONFIG) as fh:
        pin = tomllib.loads(fh.read()).get("factory_ref")
    hook = git("rev-parse", "--git-path", f"hooks/{stage}").strip()
    if not pin or not os.path.isfile(hook):
        return None
    try:
        with open(hook, errors="replace") as fh:
            m = re.search(r"= sha ([0-9a-f]{40})", fh.read())
    except (OSError, ValueError):  # a warning must never fail the hook
        return None
    if m and m.group(1) != pin:
        install = os.path.join(os.path.dirname(SELF), "install.py")
        return (
            f"local checks: {stage} stub pins factory {m.group(1)[:12]}, {CONFIG} pins {pin[:12]}; "
            f"fix: python3 {install} --repo {os.getcwd()}"
        )
    return None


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


def refresh_files(stage, extra, stdin_text):
    """Changed files for one post stage. None when there is nothing to refresh (a file checkout)."""
    if stage == "post-commit":
        return git("diff-tree", "-r", "--root", "--no-commit-id", "--name-only", "--no-renames", "HEAD").splitlines()
    if stage == "post-merge":
        return git("diff", "--name-only", "--no-renames", "ORIG_HEAD", "HEAD").splitlines()
    if stage == "post-checkout":
        old, new, flag = extra
        if flag != "1":
            return None  # a file checkout, not a branch switch
        if not old.strip("0"):
            # new worktree or clone: git passes an all-zero old commit, so every file is new
            return git("ls-tree", "-r", "--name-only", new).splitlines()
        return git("diff", "--name-only", "--no-renames", old, new).splitlines()
    files = set()  # post-rewrite: one "<old> <new>" pair per rewritten commit
    for line in stdin_text.splitlines():
        parts = line.split()
        if len(parts) >= 2:
            files.update(git("diff", "--name-only", "--no-renames", parts[0], parts[1]).splitlines())
    return sorted(files)


def spawn_ref_jobs(checks, pushed_refs, root):
    """pre-push ref jobs (`refs` globs, e.g. a v* tag): detached, so the push never waits on them. Output goes to
    <git-dir>/refresh.log. Jobs run from the git dir; {repo} is the absolute repo root."""
    git_dir = git("rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    log = os.path.join(git_dir, "refresh.log")
    for check in checks:
        if "refs" not in check or not any(fnmatch.fnmatchcase(r, g) for r in pushed_refs for g in check["refs"]):
            continue
        tool = check["run"][0]
        if shutil.which(tool) is None:
            print(f"refresh pre-push: skip {check['name']}, {tool} not on PATH")
            continue
        argv = [a.replace("{repo}", root) for a in check["run"]]
        try:
            with open(log, "ab") as fh:
                subprocess.Popen(
                    argv,
                    cwd=git_dir,
                    env=check_env(),
                    stdin=subprocess.DEVNULL,
                    stdout=fh,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
        except OSError as exc:
            print(f"refresh pre-push: {check['name']} not started: {exc}")  # never block the push
            continue
        print(f"refresh pre-push: {check['name']} started (log: {log})")


def refresh_main(argv):
    """Runs in the detached child. Every outcome returns 0: a refresh never fails git."""
    stage, extra = argv[0], argv[1:]
    stdin_text = sys.stdin.read() if stage == "post-rewrite" else ""
    try:
        os.chdir(git("rev-parse", "--show-toplevel").strip())
        if not os.path.isfile(CONFIG):
            print(f"refresh {stage}: no {CONFIG}; nothing to run")
            return 0
        checks = load_checks(CONFIG)
        files = refresh_files(stage, extra, stdin_text)
    except (HookError, ValueError) as exc:
        print(f"refresh {stage}: {exc}")
        return 0
    if files is None:
        print(f"refresh {stage}: file checkout, nothing to do")
        return 0
    root = os.getcwd()
    # Jobs run from the git dir, not the repo: a folder with its own queue.py shadows the stdlib.
    os.chdir(git("rev-parse", "--path-format=absolute", "--git-common-dir").strip())
    for check in select(checks, stage, files, None):
        tool = check["run"][0]
        if shutil.which(tool) is None:
            print(f"refresh {stage}: skip {check['name']}, {tool} not on PATH")
            continue
        matched = [f for f in files if any(path_matches(f, p) for p in check["paths"])]
        job = {**check, "run": [a.replace("{repo}", root) for a in check["run"]]}  # {repo}: absolute path
        ok, secs, detail = run_check(job, files=matched)
        if ok and check["name"].startswith("base-ast-sync"):
            # `base sync` exits 0 even when its extractor wrote no index: read the index to know.
            try:
                head = subprocess.run(
                    ["git", "-C", root, "log", "-1", "--format=%ct"], capture_output=True, text=True, timeout=30
                )
                fresh, note = base_index_age_ok(root, float(head.stdout.strip() or 0))
            # a hung or missing git ends this check only, not the loop over the next jobs
            except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
                fresh, note = None, f"git log failed: {exc}"
            if fresh is not True:
                ok, detail = False, f"base index: {note}"
        print(f"{'PASS' if ok else 'FAIL'} {check['name']} {secs:.2f}s")
        if not ok:
            print(detail.rstrip())
    return 0


def spawn_refresh(stage, extra):
    """Detached child: the hook returns at once. Post-rewrite passes its stdin on to the child."""
    try:
        stdin_text = sys.stdin.read() if stage == "post-rewrite" else ""
        log = os.path.join(git("rev-parse", "--path-format=absolute", "--git-common-dir").strip(), "refresh.log")
        with open(log, "ab") as fh:
            child = subprocess.Popen(
                [sys.executable, SELF, "refresh", stage, *extra],
                stdin=subprocess.PIPE,
                stdout=fh,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        if child.stdin:
            child.stdin.write(stdin_text.encode())
            child.stdin.close()
    except (HookError, OSError, ValueError) as exc:
        print(f"refresh {stage}: not started: {exc}")  # never block git
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["post-status"]:
        return post_status_main(argv[1:])
    if argv[:1] == ["refresh"]:
        return refresh_main(argv[1:])
    if argv[:1] and argv[0] in REFRESH_STAGES:
        return spawn_refresh(argv[0], argv[1:])
    ap = argparse.ArgumentParser(description="Run local checks for one git stage.")
    ap.add_argument("stage", choices=("pre-commit", "pre-push"))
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
            warning = stub_warning(args.stage)
            if warning:
                print(warning)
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
        if args.stage == "pre-push":
            spawn_ref_jobs(checks, [remote_ref for _, remote_ref, _ in pushes], root)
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
