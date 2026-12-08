#!/usr/bin/env python3
"""Ready one worktree for an agent and print an OK / FIXED / FAIL block.

  python3 preflight.py <repo-dir> [--new-worktree DIR --branch NAME --base origin/main]
      [--sym FILE::SYM ...] [--topic WORD ...] [--map-out PATH] [--min-gb N]
  python3 preflight.py <repo-dir> --review-clone DIR --head SHA [--topic WORD ...] [--map-out PATH]

Steps run in order. Each step fixes what it can, then checks:
  disk       disk_guard.sh. A FAIL stops the run.
  git        git fetch. With --new-worktree, add the worktree from the fresh base.
             Without it, report how far HEAD is behind the base.
  identity   The commit email must be a noreply address. Fix: set it from gh api user.
             The email is compared in code and never printed.
  hooks      Report only. The hooks are the owner's (baseline/hooks/install.py).
  toolchain  Report only. mise tools and the rust-toolchain channel must be installed.
  graph      Wait up to 60 s for a running `graphify update` on this repo (read only, ps). Rebuild graphify once
             when graph.json is not built at HEAD. Run base sync when the base index is older than HEAD.
  map        With --sym or --topic, run brief_map.py and write the map file.

Exit 1 only for a blocking FAIL: disk, a worktree that could not be made, or an identity that could not be fixed.
Python stdlib only. Tests: agent-review-gate/scripts/tests/test_preflight.py.
"""

import argparse
import datetime
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time

try:
    import tomllib
except ImportError:  # Python < 3.11: the toolchain step reports 'not checked'
    tomllib = None

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import brief_map  # noqa: E402  (reuse graph_state and run_rc)

BRIEF_MAP = os.path.join(HERE, "brief_map.py")
DISK_GUARD = os.path.join(HERE, "disk_guard.sh")
NOREPLY = "@users.noreply.github.com"
HOOK_STAGES = ("pre-commit", "pre-push")
REFRESH_STAGES = ("post-commit", "post-merge", "post-checkout", "post-rewrite")
HOOK_MARK = re.compile(r"run_checks|local-checks")
MAX_WAIT_S = int(os.environ.get("PREFLIGHT_WAIT_S", "60"))


def git(cwd, *args):
    """(exit code, stdout). Never raises: a missing git reads as a failure."""
    try:
        r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""
    return r.returncode, r.stdout.strip()


def git_common_dir(cwd):
    rc, out = git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return out if rc == 0 else None


def running_refresh(target):
    """pid (text) of a running `graphify update <target>`, from ps (read only). None when none runs.
    Matches any argv entry that is graphify (a path ending in /graphify counts), the word update,
    and the repo dir as a whole argument. `<repo>-other` does not match. Windows: 'not checked'."""
    if os.name == "nt":
        return "not checked"
    try:
        out = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    repo = os.path.abspath(target)
    tool = re.compile(r"(?:^|[\s/])graphify(?:\s|$)")
    word_update = re.compile(r"(?:^|\s)update(?:\s|$)")
    arg = re.compile(r"(?:^|\s)" + re.escape(repo) + r"(?:\s|$)")
    for ln in out.splitlines():
        pid, _, cmd = ln.strip().partition(" ")
        if (
            pid.isdigit()
            and int(pid) != os.getpid()
            and tool.search(cmd)
            and word_update.search(cmd)
            and arg.search(cmd)
        ):
            return pid
    return None


def wait_for_refresh(target):
    """Wait up to MAX_WAIT_S for a running refresh to exit, checking every 2 s. Returns the pid still running
    at the limit, 'not checked', or None when nothing runs."""
    start = time.monotonic()
    while True:
        pid = running_refresh(target)
        if pid is None or pid == "not checked":
            return pid
        left = MAX_WAIT_S - (time.monotonic() - start)
        if left <= 0:
            return pid
        time.sleep(min(2, left))


def base_index_age_ok(target, head_time):
    """(ok, note). Reads `base ast list`: the row for this repo path must be synced at or after HEAD's commit time."""
    rc, out, _ = run_out(["base", "ast", "list"], target)
    if rc != 0:
        return None, "base ast list failed"
    real = os.path.realpath(target)
    for ln in out.splitlines():
        cells = [c.strip() for c in ln.split("|")]
        if len(cells) < 5 or not cells[3].startswith(real):
            continue
        try:
            synced = datetime.datetime.fromisoformat(cells[4])
        except ValueError:
            return None, "unreadable sync time"
        fresh = synced.timestamp() >= head_time
        return fresh, "index synced" if fresh else "index older than HEAD"
    return None, "no base index for this repo"


def run_out(cmd, cwd, env=None):
    try:
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=600, env=env, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, "", str(exc)
    return r.returncode, r.stdout, r.stderr


def machine_homes():
    """Home folders to replace with ~: $HOME and the account's real home (pwd, Unix). Longest first."""
    homes = {os.path.expanduser("~")}
    if os.name != "nt":
        try:
            import pwd

            homes.add(pwd.getpwuid(os.getuid()).pw_dir)
        except (ImportError, KeyError, OSError):
            pass
    return sorted((h for h in homes if h not in ("", "~", "/")), key=len, reverse=True)


def machine_logins():
    """Login names to replace with <user>: $USER, $LOGNAME, the account name (pwd) and getpass."""
    logins = {os.environ.get("USER"), os.environ.get("LOGNAME")}
    if os.name != "nt":
        try:
            import pwd

            logins.add(pwd.getpwuid(os.getuid()).pw_name)
        except (ImportError, KeyError, OSError):
            pass
    try:
        import getpass

        logins.add(getpass.getuser())
    except (ImportError, KeyError, OSError):
        pass
    return [n for n in logins if n]


def clean_line(line):
    """The last guard before print. The home folder becomes ~, the login name <user>, the host name <host>.

    Name matches ignore case and need a non-word edge, so a short login name does not cut into other words.
    """
    for home in machine_homes():
        line = line.replace(home, "~")
    host = socket.gethostname() or ""
    names = [(n, "<host>") for n in {host, host.split(".")[0]} if n]
    names += [(n, "<user>") for n in machine_logins()]
    for name, mark in sorted(names, key=lambda pair: -len(pair[0])):
        line = re.sub(r"(?<![\w])" + re.escape(name) + r"(?![\w])", mark, line, flags=re.IGNORECASE)
    return line


class Block:
    """The output block. Each step adds one line: OK, FIXED or FAIL, a step name and one reason."""

    def __init__(self, target):
        self.target = target
        self.lines = []
        self.blocking = []

    def add(self, status, step, reason, blocking=False):
        self.lines.append(f"{status:<6}{step:<10}{reason.rstrip('.')}.")  # full stop: each line is one sentence (STE)
        if status == "FAIL" and blocking:
            self.blocking.append(step)

    def emit(self):
        head = f"preflight: {os.path.basename(self.target)}."  # the folder name only, never the full path
        if self.blocking:
            tail = f"result: NOT READY, blocked by {', '.join(self.blocking)}."
        else:
            fails = sum(1 for ln in self.lines if ln.startswith("FAIL"))
            tail = f"result: READY, {fails} item(s) to check." if fails else "result: READY."
        # The single print path: every line passes clean_line.
        print("\n".join(clean_line(ln) for ln in [head, *self.lines, tail]))


def step_disk(b, min_gb):
    rc, _, err = run_out(["bash", DISK_GUARD, str(min_gb)], HERE)
    if rc == 0:
        b.add("OK", "disk", f"enough free space (limit {min_gb} GB)")
        return True
    if "DISK LOW" in err:
        b.add("FAIL", "disk", f"below the {min_gb} GB limit", blocking=True)
    else:
        b.add("FAIL", "disk", "free space could not be read", blocking=True)
    return False


def step_git(b, target, new_wt, branch, base):
    rc, _ = git(target, "fetch", "-q", "origin")
    if rc != 0:
        b.add("FAIL", "git", "git fetch origin failed", blocking=bool(new_wt))
    else:
        b.add("OK", "git", "fetched origin")
    if new_wt:
        return step_worktree(b, target, new_wt, branch, base)
    rc1, behind = git(target, "rev-list", "--count", f"HEAD..{base}")
    rc2, ahead = git(target, "rev-list", "--count", f"{base}..HEAD")
    if rc1 != 0 or rc2 != 0:
        b.add("FAIL", "git", f"cannot compare HEAD with {base}")
    elif behind != "0":
        b.add("FAIL", "git", f"ahead {ahead}, behind {behind} of {base}: use --new-worktree")
    elif ahead != "0":
        b.add("OK", "git", f"ahead {ahead}, behind 0 of {base}")
    else:
        b.add("OK", "git", f"HEAD is level with {base}")
    return target


def step_worktree(b, repo, new_wt, branch, base):
    path = os.path.abspath(os.path.expanduser(new_wt))
    _, listing = git(repo, "worktree", "list", "--porcelain")
    if f"worktree {path}" in listing.splitlines():
        b.add("OK", "worktree", f"exists at {os.path.basename(path)}")
        return path
    # Check the folder and the branch before anything is created: a refusal leaves no branch behind.
    if os.path.isdir(path) and os.listdir(path):
        b.add("FAIL", "worktree", f"{os.path.basename(path)} is not empty: refusing to use it", blocking=True)
        return repo
    if not branch:
        b.add("FAIL", "worktree", "--new-worktree needs --branch", blocking=True)
        return repo
    rc, _ = git(repo, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}")
    if rc == 0:
        b.add("FAIL", "worktree", f"branch {branch} already exists: pick another name", blocking=True)
        return repo
    rc, out = git(repo, "rev-parse", "--short", base)
    if rc != 0:
        b.add("FAIL", "worktree", f"base {base} does not resolve", blocking=True)
        return repo
    rc, _ = git(repo, "worktree", "add", "-b", branch, path, base)
    if rc != 0:
        b.add("FAIL", "worktree", f"git worktree add failed for {branch}", blocking=True)
        return repo
    b.add("FIXED", "worktree", f"made {os.path.basename(path)} on {branch} from {base} at {out}")
    return path


def step_identity(b, target):
    rc, email = git(target, "config", "--get", "user.email")
    if rc == 0 and email.endswith(NOREPLY):
        b.add("OK", "identity", "commit email is a noreply address")
        return
    rc, out, _ = run_out(["gh", "api", "user"], target)
    try:
        user = json.loads(out)
        noreply = f"{int(user['id'])}+{user['login']}{NOREPLY}"
    except (ValueError, KeyError, TypeError):
        b.add("FAIL", "identity", "commit email is private and gh api user gave no login", blocking=True)
        return
    rc, _ = git(target, "config", "user.email", noreply)
    if rc != 0:
        b.add("FAIL", "identity", "could not set the repo email", blocking=True)
        return
    b.add("FIXED", "identity", "set the repo email to the GitHub noreply address")


def step_hooks(b, target):
    gdir = git_common_dir(target)
    _, hp = git(target, "config", "--get", "core.hooksPath")
    if hp:
        hdir = hp if os.path.isabs(hp) else os.path.join(target, hp)
        if not os.path.isdir(hdir):
            b.add("FAIL", "hooks", "core.hooksPath does not exist: owner to fix")
            return
    else:
        hdir = os.path.join(gdir or "", "hooks")
    missing = []
    for stage in HOOK_STAGES + REFRESH_STAGES:
        path = os.path.join(hdir, stage)
        try:
            with open(path) as fh:
                ok = bool(HOOK_MARK.search(fh.read()))
        except OSError:
            ok = False
        if not ok:
            missing.append(stage)
    required = [s for s in missing if s in HOOK_STAGES]
    if required:
        b.add("FAIL", "hooks", f"no local-check hook for {', '.join(required)}: owner to run install.py")
    elif missing:
        b.add("FAIL", "hooks", f"refresh hook missing for {', '.join(missing)}: owner to run install.py")
    else:
        b.add("OK", "hooks", "local-check and refresh hooks installed")


def step_toolchain(b, target):
    if tomllib is None:
        b.add("OK", "toolchain", "not checked (Python < 3.11)")
        return
    missing, checked = [], 0
    mise_path = os.path.join(target, "mise.toml")
    if os.path.isfile(mise_path):
        if shutil.which("mise") is None:
            b.add("FAIL", "toolchain", "mise.toml exists but mise is not on PATH")
            return
        with open(mise_path, "rb") as fh:
            tools = tomllib.load(fh).get("tools", {})
        for name, spec in tools.items():
            ver = spec if isinstance(spec, str) else (spec.get("version", "") if isinstance(spec, dict) else "")
            if not ver:
                continue
            checked += 1
            if subprocess.run(["mise", "where", f"{name}@{ver}"], cwd=target, capture_output=True).returncode != 0:
                missing.append(f"{name}@{ver}")
    rt_path = os.path.join(target, "rust-toolchain.toml")
    if os.path.isfile(rt_path):
        with open(rt_path, "rb") as fh:
            channel = tomllib.load(fh).get("toolchain", {}).get("channel", "")
        if channel:
            checked += 1
            if shutil.which("rustup") is None:
                missing.append(f"rust {channel} (rustup not on PATH)")
            else:
                _, out, _ = run_out(["rustup", "toolchain", "list"], target)
                if not any(ln.split()[0].startswith(channel) for ln in out.splitlines() if ln.strip()):
                    missing.append(f"rust {channel}")
    if missing:
        b.add("FAIL", "toolchain", f"missing: {', '.join(missing)}: run mise install or rustup")
    else:
        b.add("OK", "toolchain", f"{checked} pinned tool(s) installed" if checked else "no pinned tools")


def graph_fresh(target, mtime_fallback=False):
    """(fresh, note). built_at_commit decides. A missing stamp is stale: the full `graphify update` writes it
    (`--no-cluster` does not). mtime is only a fallback after a rebuild that still wrote no stamp."""
    fresh, note = brief_map.graph_state(target)
    if fresh or not mtime_fallback or "cannot compare" not in note and "no graphify-out" not in note:
        return fresh, note
    path = os.path.join(target, "graphify-out", "graph.json")
    rc, ts = git(target, "log", "-1", "--format=%ct")
    if not os.path.isfile(path) or rc != 0 or not ts:
        return False, note
    if os.path.getmtime(path) >= float(ts):
        return True, "fresh by mtime (no built_at_commit stamp)"
    return False, "stale by mtime (no built_at_commit stamp, graph older than HEAD)"


def step_graph(b, target):
    running = wait_for_refresh(target)
    if running == "not checked":
        b.add("FAIL", "graph", "refresh check not run on Windows: not checked")
        return
    if running:
        b.add("FAIL", "graph", f"refresh job {running} still running after {MAX_WAIT_S} s: not rebuilt")
        return
    fresh, note = graph_fresh(target)
    head_rc, head = git(target, "rev-parse", "HEAD")
    if not fresh:
        gfy = shutil.which("graphify")
        if gfy is None:
            b.add("FAIL", "graph", f"{note}; graphify not on PATH")
            return
        # Run from a folder outside the target: a module there named like a stdlib one shadows graphify.
        run_out([gfy, "update", os.path.abspath(target)], tempfile.gettempdir())
        fresh, note2 = graph_fresh(target, mtime_fallback=True)
        if not fresh:
            b.add("FAIL", "graph", f"graphify update did not fix it: {note2}")
            return
        b.add("FIXED", "graph", f"full graphify update at {head[:7]} ({note2})")
    else:
        b.add("OK", "graph", note)
    head_time = 0.0
    rc, ts = git(target, "log", "-1", "--format=%ct")
    if rc == 0 and ts:
        head_time = float(ts)
    ok, bnote = base_index_age_ok(target, head_time)
    if ok is True:
        b.add("OK", "base", bnote)
        return
    fresh_clone = bnote == "base ast list failed" and not os.path.isdir(os.path.join(target, ".base"))
    if bnote == "base ast list failed" and not fresh_clone:
        b.add("FAIL", "base", "base ast list failed (run: base scaffold, then base sync --ast)")
        return
    if fresh_clone:
        # A fresh clone has no .base/ folder: scaffold it, then sync the AST index once.
        run_out(["base", "scaffold"], target)
        run_out(["base", "sync", "--ast", "--yes"], target)  # unattended: never wait on the file-count prompt
    else:
        # No index, or an index older than HEAD: sync once, then prove the index with a second check.
        run_out(["base", "sync", "--ast", "--incremental"], target)
    ok, bnote = base_index_age_ok(target, head_time)
    if ok is True:
        b.add("FIXED", "base", f"{bnote} after base {'scaffold and sync' if fresh_clone else 'sync'}")
    elif ok is None:
        cmd = "base scaffold, then base sync --ast" if fresh_clone else "base sync --ast"
        b.add("FAIL", "base", f"no index for this repo (run: {cmd})")
    else:
        b.add("FAIL", "base", f"{bnote} after sync (run: base sync --ast)")


def step_map(b, target, syms, topics, out):
    if not syms and not topics:
        b.add("OK", "map", "not asked (no --sym or --topic)")
        return
    cmd = [sys.executable, BRIEF_MAP, "--repo-dir", target, "--out", out]
    for s in syms:
        cmd += ["--sym", s]
    for t in topics:
        cmd += ["--topic", t]
    rc, so, se = run_out(cmd, HERE)
    if rc != 0:
        b.add("FAIL", "map", (se.strip().splitlines() or ["brief_map failed"])[-1][:100])
        return
    b.add("OK", "map", f"written to {os.path.basename(out)}")


def step_review_clone(b, repo, dest, head, syms, topics, out):
    """Clone the repo at the PR head into dest and build it. Python repos need no build."""
    path = os.path.abspath(os.path.expanduser(dest))
    if os.path.isdir(path) and os.listdir(path):
        b.add("FAIL", "clone", f"{os.path.basename(path)} is not empty: refusing to use it", blocking=True)
        return
    # shortcut: the clone comes from the local repo, so the head must already be fetched there, upgrade: fetch from origin.
    rc, _, _ = run_out(["git", "clone", "-q", "--no-checkout", repo, path], HERE)
    if rc != 0:
        b.add("FAIL", "clone", "git clone failed", blocking=True)
        return
    rc, _, _ = run_out(["git", "-C", path, "checkout", "-q", "--detach", head], HERE)
    if rc != 0:
        b.add("FAIL", "clone", f"head {head[:12]} is not in the repo: fetch the PR first", blocking=True)
        return
    b.add("FIXED", "clone", f"made {os.path.basename(path)} at {head[:7]}")
    if os.path.isfile(os.path.join(path, "Cargo.toml")):
        rc, _, _ = run_out(["cargo", "build", "--release"], path)
        if rc != 0:
            b.add("FAIL", "build", "cargo build --release failed", blocking=True)
            return
        b.add("OK", "build", "cargo build --release done")
    else:
        b.add("OK", "build", "no build for this repo (not Rust)")
    if syms or topics:
        # A clone has no AST index yet: scaffold and sync it, as step_graph does for a fresh clone.
        run_out(["base", "scaffold"], path)
        run_out(["base", "sync", "--ast", "--yes"], path)
    step_map(b, path, syms, topics, out)


def main(argv=None):
    p = argparse.ArgumentParser(description="Ready a worktree and print an OK/FIXED/FAIL block.")
    p.add_argument("repo_dir")
    p.add_argument("--new-worktree")
    p.add_argument("--branch")
    p.add_argument("--base", default="origin/main")
    p.add_argument("--sym", action="append", default=[])
    p.add_argument("--topic", action="append", default=[])
    p.add_argument("--map-out")
    p.add_argument("--min-gb", type=int, default=20)
    p.add_argument("--review-clone", metavar="DIR", help="clone the repo at --head into DIR and build it, then stop")
    p.add_argument("--head", help="PR head sha for --review-clone")
    a = p.parse_args(argv)
    # Resolve now, against the caller's folder: map.py runs with cwd at the script folder.
    if a.map_out:
        a.map_out = os.path.abspath(a.map_out)
    repo = os.path.abspath(os.path.expanduser(a.repo_dir))
    if a.review_clone:
        if not a.head:
            p.error("--review-clone needs --head")
        b = Block(repo)
        if not step_disk(b, a.min_gb):
            b.emit()
            return 1
        out = a.map_out or os.path.join(
            os.path.expanduser("~/.hermes/cache/scratch"), f"map-{os.path.basename(os.path.abspath(a.review_clone))}.md"
        )
        step_review_clone(b, repo, a.review_clone, a.head, a.sym, a.topic, out)
        b.emit()
        return 1 if b.blocking else 0
    b = Block(repo)
    if not step_disk(b, a.min_gb):
        b.emit()
        return 1
    target = step_git(b, repo, a.new_worktree, a.branch, a.base)
    b.target = target
    step_identity(b, target)
    step_hooks(b, target)
    step_toolchain(b, target)
    step_graph(b, target)
    out = a.map_out or os.path.join(os.path.expanduser("~/.hermes/cache/scratch"), f"map-{os.path.basename(target)}.md")
    step_map(b, target, a.sym, a.topic, out)
    b.emit()
    return 1 if b.blocking else 0


if __name__ == "__main__":
    sys.exit(main())
