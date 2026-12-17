"""Tests for preflight.py on scratch git repos. graphify, gh and base are fake programs on PATH.

Run: python3 -m unittest discover agent-review-gate/scripts/tests
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..")
PREFLIGHT = os.path.join(SCRIPTS, "preflight.py")
DISK_GUARD = os.path.join(SCRIPTS, "disk_guard.sh")
PRIVATE = "secret.person@example.invalid"
NOREPLY = "4242+octo@users.noreply.github.com"

# graphify stub: `update <dir>` writes graph.json with NO built_at_commit (what a worktree graph looks like).
FAKE_GRAPHIFY = """#!/bin/sh
echo "graphify $*" >> "$FAKE_LOG"
if [ "$1" = update ]; then
  mkdir -p "$2/graphify-out"
  # Like the real tool (probe 2026-12-06, loopview copy): the full update stamps HEAD, --no-cluster does not.
  if [ "$3" = "--no-cluster" ] || [ -n "$FAKE_NO_STAMP" ]; then
    printf '{"nodes": [], "links": []}' > "$2/graphify-out/graph.json"
  else
    printf '{"built_at_commit": "%s", "nodes": [], "links": []}' "$(git -C "$2" rev-parse HEAD)" > "$2/graphify-out/graph.json"
  fi
fi
"""

# ps stub: prints FAKE_PS (one process line, or nothing). Preflight only reads it.
FAKE_PS = """#!/bin/sh
printf '%s\\n' "$FAKE_PS"
"""

# gh stub: only `api user` answers, with the id and login (never the private email).
FAKE_GH = """#!/bin/sh
echo "gh $*" >> "$FAKE_LOG"
if [ "$1" = api ] && [ "$2" = user ]; then echo '{"id": 4242, "login": "octo"}'; exit 0; fi
exit 1
"""

# base stub: `ast list` has one fresh row for FAKE_BASE_PATH; `sync` and `ensure` only log.
FAKE_BASE = """#!/bin/sh
echo "base $*" >> "$FAKE_LOG"
if [ "$1" = scaffold ]; then mkdir -p .base; fi
if [ "$1" = ast ] && [ "$2" = list ]; then
  # FAKE_BASE_NEEDS_SCAFFOLD: like the real CLI, ast list fails until .base/ exists in the cwd.
  if [ -n "$FAKE_BASE_NEEDS_SCAFFOLD" ] && [ ! -d .base ]; then echo "no .base folder" >&2; exit 1; fi
  echo "| app | entities | map | last synced |"
  echo "|-----|----------|-----|-------------|"
  if [ -z "$FAKE_BASE_NOROW" ] || [ -f "$FAKE_BASE_MARK" ]; then
    echo "| repo | 3 | $FAKE_BASE_PATH | 2099-01-01T00:00:00+00:00 |"
  fi
fi
if [ "$1" = sync ] && [ -n "$FAKE_BASE_SYNC_CREATES" ]; then touch "$FAKE_BASE_MARK"; fi
exit 0
"""


def git(cwd, *args):
    return subprocess.run(
        ["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


from sandbox import SandboxTestCase  # noqa: E402


class PreflightTest(SandboxTestCase):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.mkdtemp(prefix="pf-test-")
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)
        self.log = os.path.join(self.tmp, "calls.log")
        open(self.log, "w").close()
        for name, body in (("graphify", FAKE_GRAPHIFY), ("gh", FAKE_GH), ("base", FAKE_BASE), ("ps", FAKE_PS)):
            path = os.path.join(self.bin, name)
            with open(path, "w") as fh:
                fh.write(body)
            os.chmod(path, 0o755)
        # origin (bare) with one commit on main, and a clone that is the repo under test.
        self.origin = os.path.join(self.tmp, "origin.git")
        seed = os.path.join(self.tmp, "seed")
        os.makedirs(seed)
        git(seed, "init", "-q", "-b", "main")
        with open(os.path.join(seed, "a.py"), "w") as fh:
            fh.write("def f():\n    return 1\n")
        git(seed, "add", "a.py")
        git(seed, "commit", "-q", "-m", "init")
        subprocess.run(
            ["git", "init", "-q", "--bare", "-b", "main", self.origin], check=True
        )  # not master: Linux default
        git(seed, "remote", "add", "origin", self.origin)
        git(seed, "push", "-q", "origin", "main")
        self.repo = os.path.join(self.tmp, "repo")
        subprocess.run(["git", "clone", "-q", self.origin, self.repo], check=True, capture_output=True)
        git(self.repo, "config", "user.email", "t@example.invalid")
        self.base_path = os.path.join(os.path.realpath(self.repo), ".base-ast", "ast.ttl")
        self.env = {
            **os.environ,
            "PATH": self.bin + os.pathsep + os.environ["PATH"],
            "FAKE_LOG": self.log,
            "FAKE_BASE_PATH": self.base_path,
            "FAKE_BASE_MARK": os.path.join(self.tmp, "base-indexed"),
        }
        self.orig_path = os.environ["PATH"]

    def tearDown(self):
        # trash is the owner's delete tool; a test tree is removed with shutil (scratch dirs only).
        shutil.rmtree(self.tmp, ignore_errors=True)

    def preflight(self, *args, env=None):
        # The real disk is not under test here: limit 0 unless the test sets its own.
        if "--min-gb" not in args:
            args = (*args, "--min-gb", "0")
        r = subprocess.run(
            [sys.executable, PREFLIGHT, *args], capture_output=True, text=True, env=env or self.env, timeout=120
        )
        # Collapse the column padding so assertions read "FIXED worktree", not the padded columns.
        out = "\n".join(" ".join(ln.split()) for ln in r.stdout.splitlines())
        return r.returncode, out, r.stderr

    def calls(self):
        with open(self.log) as fh:
            return fh.read()

    def write_graph(self, stamp=None, age_s=None):
        d = os.path.join(self.repo, "graphify-out")
        os.makedirs(d, exist_ok=True)
        data = {"nodes": [], "links": []}
        if stamp is not None:
            data["built_at_commit"] = stamp
        path = os.path.join(d, "graph.json")
        with open(path, "w") as fh:
            json.dump(data, fh)
        if age_s is not None:
            t = time.time() - age_s
            os.utime(path, (t, t))


class AcceptanceTest(PreflightTest):
    def test_stale_graph_gets_full_rebuild(self):
        # Stamp names another commit: brief_map says stale, so preflight runs the full graphify update once.
        self.write_graph(stamp="0" * 40)
        code, out, _ = self.preflight(self.repo)
        self.assertEqual(code, 0, out)
        self.assertIn("FIXED graph", out)
        self.assertIn("update " + self.repo, self.calls())
        self.assertNotIn("--no-cluster", self.calls())
        head = git(self.repo, "rev-parse", "HEAD")
        with open(os.path.join(self.repo, "graphify-out", "graph.json")) as fh:
            self.assertEqual(json.load(fh)["built_at_commit"], head)
        code, out, _ = self.preflight(self.repo)
        self.assertIn("OK graph", out)
        self.assertEqual(self.calls().count("graphify update"), 1)

    def test_missing_stamp_triggers_full_rebuild(self):
        # A worktree graph written with --no-cluster has no stamp: preflight runs the full update, not a skip.
        self.write_graph(stamp=None, age_s=0)
        code, out, _ = self.preflight(self.repo)
        self.assertEqual(code, 0, out)
        self.assertIn("FIXED graph", out)
        self.assertEqual(self.calls().count("graphify update"), 1)
        self.assertNotIn("--no-cluster", self.calls())

    def test_stamp_still_missing_after_rebuild_falls_back_to_mtime(self):
        # If even the full update writes no stamp, the mtime check decides, and the line says so.
        env = {**self.env, "FAKE_NO_STAMP": "1"}
        self.write_graph(stamp=None, age_s=86400 * 3)
        code, out, _ = self.preflight(self.repo, env=env)
        self.assertEqual(code, 0, out)
        self.assertIn("FIXED graph", out)
        self.assertIn("fresh by mtime", out)

    def test_private_email_is_fixed_and_never_printed(self):
        git(self.repo, "config", "user.email", PRIVATE)
        code, out, _ = self.preflight(self.repo)
        self.assertEqual(code, 0, out)
        self.assertIn("FIXED identity", out)
        self.assertNotIn(PRIVATE, out)
        self.assertNotIn("octo", out)  # the GitHub login is not printed
        self.assertIn("set the repo email to the GitHub noreply address", out)
        read = subprocess.run(["git", "config", "--get", "user.email"], cwd=self.repo, capture_output=True, text=True)
        self.assertEqual(read.stdout.strip(), NOREPLY)

    def test_missing_worktree_is_made_from_base(self):
        wt = os.path.join(self.tmp, "wt-preflight")
        code, out, _ = self.preflight(self.repo, "--new-worktree", wt, "--branch", "feat/pf")
        self.assertEqual(code, 0, out)
        self.assertIn("FIXED worktree", out)
        base_sha = git(self.repo, "rev-parse", "origin/main")
        self.assertEqual(git(wt, "rev-parse", "HEAD"), base_sha)
        self.assertEqual(git(wt, "rev-parse", "--abbrev-ref", "HEAD"), "feat/pf")

    def test_fresh_clone_without_base_dir_ends_with_base_fixed(self):
        # No .base/ in the clone: ast list fails, so preflight scaffolds, syncs, and rechecks.
        self.write_graph(stamp=None, age_s=0)
        env = {**self.env, "FAKE_BASE_NEEDS_SCAFFOLD": "1"}
        self.assertFalse(os.path.isdir(os.path.join(self.repo, ".base")))
        code, out, _ = self.preflight(self.repo, env=env)
        self.assertEqual(code, 0, out)
        self.assertIn("FIXED base", out)
        self.assertNotIn("FAIL base", out)
        calls = self.calls()
        self.assertIn("base scaffold", calls)
        self.assertIn("base sync --ast", calls)
        self.assertLess(calls.index("base scaffold"), calls.index("base sync --ast"))

    def test_relative_map_out_lands_in_callers_folder(self):
        # Run from another folder with a relative --map-out: the map must land there, not in the script folder.
        caller = os.path.join(self.tmp, "caller")
        os.makedirs(caller)
        self.write_graph(stamp="0" * 40)
        # preflight.py runs brief_map from its own folder, so the old ../ path lands one level above scripts/.
        stray = os.path.normpath(os.path.join(os.path.dirname(PREFLIGHT), "..", "map-rel87.md"))
        try:
            r = subprocess.run(
                [
                    sys.executable,
                    PREFLIGHT,
                    self.repo,
                    "--min-gb",
                    "0",
                    "--sym",
                    "a.py::f",
                    "--map-out",
                    "../map-rel87.md",
                ],
                capture_output=True,
                text=True,
                env=self.env,
                cwd=caller,
                timeout=120,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertTrue(os.path.isfile(os.path.join(self.tmp, "map-rel87.md")))
            self.assertFalse(os.path.exists(stray))
        finally:
            if os.path.exists(stray):
                os.remove(stray)  # the old behaviour leaves this untracked file in the factory repo

    def test_disk_fail_stops_the_run(self):
        code, out, _ = self.preflight(self.repo, "--min-gb", "100000000")
        self.assertEqual(code, 1)
        lines = out.splitlines()
        self.assertTrue(lines[1].startswith("FAIL disk"), out)
        self.assertEqual(len(lines), 3, out)  # header, disk FAIL, result: no later step ran
        self.assertNotIn("graphify", self.calls())


class DiskGuardTest(SandboxTestCase):
    """disk_guard.sh reads free space with df -Pk (POSIX). A fake df stands in for each case."""

    def setUp(self):
        super().setUp()
        self.tmp = tempfile.mkdtemp(prefix="pf-df-")
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def guard(self, df_output, *args):
        df = os.path.join(self.bin, "df")
        with open(df, "w") as fh:
            fh.write("#!/bin/sh\ncat <<'DFEOF'\n" + df_output + "\nDFEOF\n")
        os.chmod(df, 0o755)
        env = {**os.environ, "PATH": self.bin + os.pathsep + os.environ["PATH"]}
        return subprocess.run(["bash", DISK_GUARD, *args], capture_output=True, text=True, env=env)

    def test_posix_df_gives_gb(self):
        out = "Filesystem 1024-blocks Used Available Capacity Mounted on\n/dev/sda1 100000000 1 52428800 1% /"
        r = self.guard(out, "20")
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout.strip(), "disk ok")
        self.assertNoFacts(r.stdout + r.stderr)

    def test_low_disk_fails(self):
        out = "Filesystem 1024-blocks Used Available Capacity Mounted on\n/dev/sda1 100000000 1 52428800 1% /"
        r = self.guard(out, "100")
        self.assertEqual(r.returncode, 1)
        self.assertIn("DISK LOW: below 100 GB", r.stderr)
        self.assertNoFacts(r.stdout + r.stderr)

    def assertNoFacts(self, text):
        self.assertNotRegex(text, r"\d+(\.\d+)?\s*GB free")

    def test_unreadable_df_fails_clearly(self):
        r = self.guard("garbage output", "20")
        self.assertEqual(r.returncode, 1)
        self.assertIn("DISK UNKNOWN", r.stderr)
        self.assertNotIn("disk ok", r.stdout)
        self.assertNoFacts(r.stdout + r.stderr)

    def test_real_df(self):
        r = subprocess.run(["bash", DISK_GUARD, "1"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "disk ok")
        self.assertNoFacts(r.stdout + r.stderr)


class RunningRefreshTest(PreflightTest):
    def running(self, line):
        return {**self.env, "FAKE_PS": line, "PREFLIGHT_WAIT_S": "1"}

    def test_running_graphify_update_is_waited_on_and_not_rebuilt(self):
        env = self.running(f"4242 graphify update {self.repo}")
        self.write_graph(stamp=None, age_s=0)
        code, out, _ = self.preflight(self.repo, env=env)
        self.assertIn("FAIL graph", out)
        self.assertIn("4242", out)
        self.assertNotIn("graphify update", self.calls())

    def test_real_interpreter_process_is_detected(self):
        # The real shape: python3 <path>/graphify update <repo>. ps shows the interpreter first.
        fake = os.path.join(self.tmp, "graphify")
        with open(fake, "w") as fh:
            fh.write("import time\ntime.sleep(60)\n")
        proc = subprocess.Popen([sys.executable, fake, "update", self.repo])
        try:
            time.sleep(0.5)
            env = {**self.env, "PATH": self.orig_path, "PREFLIGHT_WAIT_S": "1"}
            code, out, _ = self.preflight(self.repo, env=env)
        finally:
            proc.kill()
            proc.wait()
        self.assertIn("FAIL graph", out, out)
        self.assertIn("still running", out, out)
        self.assertNotIn("graphify update", self.calls())

    def test_other_repo_update_is_ignored(self):
        env = self.running(f"4242 graphify update {self.repo}-other")
        self.write_graph(stamp=None, age_s=0)
        code, out, _ = self.preflight(self.repo, env=env)
        self.assertIn("FIXED graph", out)  # not blocked: the rebuild ran
        self.assertIn("graphify update", self.calls())

    def test_no_running_refresh_continues(self):
        self.write_graph(stamp="0" * 40)
        code, out, _ = self.preflight(self.repo, env=self.running(""))
        self.assertIn("FIXED graph", out)


class BaseAndWorktreeTest(PreflightTest):
    def test_base_without_index_after_sync_is_a_non_blocking_fail(self):
        self.write_graph(stamp=None, age_s=0)
        env = {**self.env, "FAKE_BASE_NOROW": "1"}
        code, out, _ = self.preflight(self.repo, env=env)
        self.assertEqual(code, 0, out)
        self.assertIn("FAIL base no index for this repo (run: base sync --ast)", out)
        self.assertIn("base sync", self.calls())
        self.assertNotIn("FIXED base", out)

    def test_base_index_created_by_sync_is_fixed_after_recheck(self):
        self.write_graph(stamp=None, age_s=0)
        env = {**self.env, "FAKE_BASE_NOROW": "1", "FAKE_BASE_SYNC_CREATES": "1"}
        code, out, _ = self.preflight(self.repo, env=env)
        self.assertIn("FIXED base", out)

    def test_refused_worktree_leaves_no_branch(self):
        wt = os.path.join(self.tmp, "busy")
        os.makedirs(wt)
        with open(os.path.join(wt, "keep.txt"), "w") as fh:
            fh.write("not empty")
        code, out, _ = self.preflight(self.repo, "--new-worktree", wt, "--branch", "feat/refused")
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL worktree", out)
        read = subprocess.run(
            ["git", "rev-parse", "--verify", "--quiet", "refs/heads/feat/refused"], cwd=self.repo, capture_output=True
        )
        self.assertNotEqual(read.returncode, 0)

    def test_ahead_count_is_printed(self):
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "local only")
        self.write_graph(stamp=None, age_s=0)
        code, out, _ = self.preflight(self.repo)
        self.assertIn("OK git ahead 1, behind 0 of origin/main", out)
        self.assertNotIn("level", out.split("git ahead")[0])

    def test_toolchain_is_not_checked_without_tomllib(self):
        self.write_graph(stamp=None, age_s=0)
        wrapper = (
            "import sys, runpy\n"
            "sys.modules['tomllib'] = None\n"  # any import of tomllib now fails, as on Python 3.9
            f"sys.argv = [{PREFLIGHT!r}, {self.repo!r}, '--min-gb', '0']\n"
            f"runpy.run_path({PREFLIGHT!r}, run_name='__main__')\n"
        )
        r = subprocess.run([sys.executable, "-c", wrapper], capture_output=True, text=True, env=self.env)
        out = "\n".join(" ".join(ln.split()) for ln in r.stdout.splitlines())
        self.assertIn("OK toolchain not checked (Python < 3.11)", out, r.stderr)
        self.assertIn("graph", out)  # the rest still ran


class NoMachineFactsTest(PreflightTest):
    """Preflight prints no home path, user name, host name, free amount or time stamp."""

    FAKE_HOME_NAME = "zzhomeq7"
    FAKE_USER = "zzuserq7"
    FAKE_HOST = "zzhostq7"

    def run_as_fake_machine(self, *args):
        fake_home = os.path.join(self.tmp, self.FAKE_HOME_NAME)
        os.makedirs(fake_home, exist_ok=True)  # disk_guard reads free space of $HOME, so it must exist
        env = {
            **self.env,
            "HOME": fake_home,
            "USER": self.FAKE_USER,
        }
        # socket.gethostname is patched before preflight runs, so the host name is a fake one.
        wrapper = (
            "import socket, sys, runpy\n"
            f"socket.gethostname = lambda: {self.FAKE_HOST + '.local'!r}\n"
            f"sys.argv = [{PREFLIGHT!r}, *{list(args)!r}]\n"
            f"runpy.run_path({PREFLIGHT!r}, run_name='__main__')\n"
        )
        r = subprocess.run([sys.executable, "-c", wrapper], capture_output=True, text=True, env=env, timeout=120)
        return r.returncode, r.stdout + r.stderr

    def test_output_has_no_home_user_host_free_amount_or_time_stamp(self):
        self.write_graph(stamp=None, age_s=0)
        wt = os.path.join(self.tmp, "wt-q7")
        code, out = self.run_as_fake_machine(
            self.repo,
            "--min-gb",
            "1",
            "--sym",
            "a.py::f",
            "--map-out",
            os.path.join(self.tmp, "map-q7.md"),
            "--new-worktree",
            wt,
            "--branch",
            "feat/q7",
        )
        self.assertEqual(code, 0, out)
        self.assertIn("FIXED worktree", out)
        for secret in (self.FAKE_HOME_NAME, self.FAKE_USER, self.FAKE_HOST, self.tmp, self.repo):
            self.assertNotIn(secret, out)
        self.assertNotRegex(out, r"\d+(\.\d+)?\s*GB free")
        self.assertNotRegex(out, r"\d{4}-\d{2}-\d{2}")  # no date or time stamp
        self.assertIn("preflight: wt-q7.", out)  # the folder name only, here the new worktree

    def test_clean_line_replaces_home_user_and_host(self):
        from unittest import mock

        sys.path.insert(0, SCRIPTS)
        try:
            import preflight
        finally:
            sys.path.pop(0)
        with mock.patch.dict(os.environ, {"HOME": "/home/zzhomeq7", "USER": "zzuserq7"}):
            with mock.patch("socket.gethostname", return_value="ZZHOSTQ7.local"):
                line = preflight.clean_line("/home/zzhomeq7/x zzuserq7 zzhostq7.local zzuserq7x")
        self.assertEqual(line, "~/x <user> <host> zzuserq7x")

    def test_real_home_is_replaced_even_when_home_env_is_elsewhere(self):
        import pwd
        from unittest import mock

        real = pwd.getpwuid(os.getuid()).pw_dir
        if real in ("", "/", "~"):
            self.skipTest("no real home folder to test")
        sys.path.insert(0, SCRIPTS)
        try:
            import preflight
        finally:
            sys.path.pop(0)
        with mock.patch.dict(os.environ, {"HOME": "/tmp/zz-other-home"}):
            line = preflight.clean_line(f"map: cannot read {real}/notes.md")
        self.assertEqual(line, "map: cannot read ~/notes.md")
        self.assertNotIn(real, line)

    def test_map_error_line_goes_through_the_single_print_path(self):
        import contextlib
        import io
        import pwd
        from unittest import mock

        real = pwd.getpwuid(os.getuid()).pw_dir
        if real in ("", "/", "~"):
            self.skipTest("no real home folder to test")
        sys.path.insert(0, SCRIPTS)
        try:
            import preflight
        finally:
            sys.path.pop(0)
        b = preflight.Block(os.path.join(self.tmp, "repo"))
        b.add("FAIL", "map", f"brief_map: cannot read {real}/x.py as {self.FAKE_USER}")
        buf = io.StringIO()
        with mock.patch.dict(os.environ, {"USER": self.FAKE_USER}), contextlib.redirect_stdout(buf):
            b.emit()
        out = buf.getvalue()
        self.assertIn("~/x.py", out)
        self.assertIn("<user>", out)
        self.assertNotIn(real, out)
        self.assertNotIn(self.FAKE_USER, out)


class ReviewCloneTest(PreflightTest):
    """--review-clone: the reviewer's clone is at the PR head and built before the reviewer starts."""

    def setUp(self):
        super().setUp()
        # cargo stub: logs its call; FAKE_CARGO_FAIL makes the build fail.
        cargo = os.path.join(self.bin, "cargo")
        with open(cargo, "w") as fh:
            fh.write('#!/bin/sh\necho "cargo $*" >> "$FAKE_LOG"\n[ -z "$FAKE_CARGO_FAIL" ]\n')
        os.chmod(cargo, 0o755)
        self.dest = os.path.join(self.tmp, "pr-110")

    def head_commit(self, *names):
        names = names or ("new.py",)
        for name in names:
            with open(os.path.join(self.repo, name), "w") as fh:
                fh.write("x = 1\n")
        git(self.repo, "add", *names)
        git(self.repo, "commit", "-q", "-m", "pr head")
        return git(self.repo, "rev-parse", "HEAD")

    def test_clone_is_at_head_and_python_needs_no_build(self):
        head = self.head_commit()
        code, out, _ = self.preflight(self.repo, "--review-clone", self.dest, "--head", head)
        self.assertEqual(code, 0, out)
        self.assertIn("FIXED clone made pr-110 at", out)
        self.assertIn("OK build no build for this repo", out)
        self.assertEqual(git(self.dest, "rev-parse", "HEAD"), head)
        self.assertNotIn("cargo", self.calls())

    def test_rust_clone_gets_cargo_build_release(self):
        head = self.head_commit("Cargo.toml")
        code, out, _ = self.preflight(self.repo, "--review-clone", self.dest, "--head", head)
        self.assertEqual(code, 0, out)
        self.assertIn("OK build cargo build --release done", out)
        self.assertIn("cargo build --release", self.calls())

    def test_failed_build_blocks(self):
        head = self.head_commit("Cargo.toml")
        env = dict(self.env, FAKE_CARGO_FAIL="1")
        code, out, _ = self.preflight(self.repo, "--review-clone", self.dest, "--head", head, env=env)
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL build cargo build --release failed", out)
        self.assertIn("result: NOT READY, blocked by build.", out)

    def test_unknown_head_blocks(self):
        code, out, _ = self.preflight(self.repo, "--review-clone", self.dest, "--head", "0" * 40)
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL clone head 000000000000 is not in the repo", out)

    def test_nonempty_clone_folder_is_refused(self):
        os.makedirs(self.dest)
        with open(os.path.join(self.dest, "keep.txt"), "w") as fh:
            fh.write("mine")
        head = self.head_commit()
        code, out, _ = self.preflight(self.repo, "--review-clone", self.dest, "--head", head)
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL clone pr-110 is not empty: refusing to use it", out)

    def test_clone_with_topic_gets_its_own_index_before_the_map(self):
        head = self.head_commit()
        self.preflight(self.repo, "--review-clone", self.dest, "--head", head, "--topic", "preflight")
        self.assertIn("base scaffold", self.calls())
        self.assertIn("base sync --ast --yes", self.calls())

    def test_head_is_required(self):
        code, _, err = self.preflight(self.repo, "--review-clone", self.dest)
        self.assertEqual(code, 2, err)
        self.assertIn("--review-clone needs --head", err)


class FormatTest(PreflightTest):
    def test_block_is_at_most_12_lines_with_status_words(self):
        self.write_graph(stamp=None, age_s=0)
        code, out, _ = self.preflight(self.repo, "--sym", "a.py::f")
        lines = out.splitlines()
        self.assertLessEqual(len(lines), 12, out)
        for ln in lines[1:-1]:
            self.assertRegex(ln, r"^(OK|FIXED|FAIL)\s", ln)
        self.assertTrue(lines[-1].startswith("result:"), out)


class SharedBaseCheckTest(unittest.TestCase):
    def test_preflight_and_refresh_runner_share_one_base_check(self):
        for path in (SCRIPTS, os.path.join(SCRIPTS, "..", "..", "baseline", "hooks")):
            sys.path.insert(0, os.path.abspath(path))
        import base_index
        import preflight
        import run_checks

        self.assertIs(preflight.base_index_age_ok, base_index.base_index_age_ok)
        self.assertIs(run_checks.base_index_age_ok, base_index.base_index_age_ok)

    def test_both_preflight_copies_share_the_check_and_stay_identical(self):
        import importlib.util

        sys.path.insert(0, os.path.abspath(os.path.join(SCRIPTS, "..", "..", "baseline", "hooks")))
        import base_index

        repo = os.path.abspath(os.path.join(SCRIPTS, "..", ".."))
        agent = os.path.join(SCRIPTS, "preflight.py")
        skill = os.path.join(repo, "skills", "pr-review-gate", "scripts", "preflight.py")
        for path in (agent, skill):
            with open(path, encoding="utf-8") as fh:
                self.assertNotIn("def base_index_age_ok", fh.read(), f"{path} has its own copy of the check")
        with open(agent, "rb") as a, open(skill, "rb") as b:
            self.assertEqual(a.read(), b.read(), "the two preflight.py copies must stay byte-identical")
        skill_base = os.path.join(repo, "skills", "pr-review-gate", "scripts", "base_index.py")
        with open(os.path.join(repo, "baseline", "hooks", "base_index.py"), "rb") as a, open(skill_base, "rb") as b:
            self.assertEqual(a.read(), b.read(), "the skill's base_index.py must stay byte-identical to baseline/hooks")
        spec = importlib.util.spec_from_file_location("skill_preflight", skill)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertIs(module.base_index_age_ok, base_index.base_index_age_ok)


if __name__ == "__main__":
    unittest.main()
