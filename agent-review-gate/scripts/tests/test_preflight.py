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
if [ "$1" = ast ] && [ "$2" = list ]; then
  echo "| app | entities | map | last synced |"
  echo "|-----|----------|-----|-------------|"
  echo "| repo | 3 | $FAKE_BASE_PATH | 2099-01-01T00:00:00+00:00 |"
fi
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


class PreflightTest(unittest.TestCase):
    def setUp(self):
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
        subprocess.run(["git", "init", "-q", "--bare", self.origin], check=True)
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
        }

    def tearDown(self):
        # trash is the owner's delete tool; a test tree is removed with shutil (scratch dirs only).
        shutil.rmtree(self.tmp, ignore_errors=True)

    def preflight(self, *args, env=None):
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

    def test_disk_fail_stops_the_run(self):
        code, out, _ = self.preflight(self.repo, "--min-gb", "100000000")
        self.assertEqual(code, 1)
        lines = out.splitlines()
        self.assertTrue(lines[1].startswith("FAIL disk"), out)
        self.assertEqual(len(lines), 3, out)  # header, disk FAIL, result: no later step ran
        self.assertNotIn("graphify", self.calls())


class DiskGuardTest(unittest.TestCase):
    def test_ok_and_low(self):
        ok = subprocess.run(["bash", DISK_GUARD, "1"], capture_output=True, text=True)
        self.assertEqual(ok.returncode, 0)
        self.assertIn("disk ok:", ok.stdout)
        low = subprocess.run(["bash", DISK_GUARD, "100000000"], capture_output=True, text=True)
        self.assertEqual(low.returncode, 1)
        self.assertIn("DISK LOW", low.stderr)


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


class FormatTest(PreflightTest):
    def test_block_is_at_most_12_lines_with_status_words(self):
        self.write_graph(stamp=None, age_s=0)
        code, out, _ = self.preflight(self.repo, "--sym", "a.py::f")
        lines = out.splitlines()
        self.assertLessEqual(len(lines), 12, out)
        for ln in lines[1:-1]:
            self.assertRegex(ln, r"^(OK|FIXED|FAIL)\s", ln)
        self.assertTrue(lines[-1].startswith("result:"), out)


if __name__ == "__main__":
    unittest.main()
