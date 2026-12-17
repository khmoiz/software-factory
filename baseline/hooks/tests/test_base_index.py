"""The refresh runner logs FAIL for a base-ast-sync job that left no index, and runs the same check as preflight.py.

`base` is a stub on PATH: `sync` exits 0 and writes the index only when FAKE_BASE_WRITES is set.
"""

import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import base_index  # noqa: E402
import run_checks as rc  # noqa: E402

STUB = """#!/bin/sh
echo "base $*" >> "$FAKE_LOG"
if [ "$1" = sync ] && [ -n "$FAKE_BASE_WRITES" ]; then touch "$FAKE_INDEX"; fi
if [ "$1" = ast ] && [ "$2" = list ] && [ -f "$FAKE_INDEX" ]; then
  echo "| repo | 3 | $(pwd -P) | 2099-01-01T00:00:00+00:00 |"
fi
exit 0
"""

CONFIG = """[[checks]]
name = "base-ast-sync-commit"
run = ["base", "sync", "--ast", "--incremental", "--yes", "--target", "{repo}"]
paths = ["**"]
stage = "post-commit"
"""


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", repo, "-c", "user.email=t@example.invalid", "-c", "user.name=t", *args],
        capture_output=True,
        text=True,
        check=True,
    ).stdout


class RefreshBaseIndexTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.repo = str(root / "repo")
        self.bin = root / "bin"
        self.log = root / "calls.log"
        self.index = root / "index"
        os.makedirs(self.bin)
        os.makedirs(os.path.join(self.repo, ".github"))
        (self.bin / "base").write_text(STUB)
        os.chmod(self.bin / "base", 0o755)
        Path(self.repo, ".github", "local-checks.toml").write_text(CONFIG)
        Path(self.repo, "a.py").write_text("x = 1\n")
        git(self.repo, "init", "-q")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "init")

    def tearDown(self):
        self.tmp.cleanup()

    def refresh(self, writes_index):
        env = {
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
            "FAKE_LOG": str(self.log),
            "FAKE_INDEX": str(self.index),
        }
        if writes_index:
            env["FAKE_BASE_WRITES"] = "1"
        cwd = os.getcwd()
        os.chdir(self.repo)
        try:
            with mock.patch.dict(os.environ, env), redirect_stdout(io.StringIO()) as out:
                code = rc.refresh_main(["post-commit"])
        finally:
            os.chdir(cwd)
        return code, out.getvalue()

    def calls(self):
        return self.log.read_text() if self.log.exists() else ""

    def test_sync_that_writes_no_index_logs_fail_with_reason(self):
        code, out = self.refresh(writes_index=False)
        self.assertEqual(code, 0)
        self.assertIn("FAIL base-ast-sync-commit", out)
        self.assertIn("base index: no base index for this repo", out)
        self.assertNotIn("PASS base-ast-sync", out)

    def test_sync_that_writes_the_index_logs_pass_after_the_check(self):
        code, out = self.refresh(writes_index=True)
        self.assertEqual(code, 0)
        self.assertIn("PASS base-ast-sync-commit", out)
        self.assertIn("base ast list", self.calls())

    def test_git_log_oserror_fails_the_check_and_the_loop_runs_the_next_job(self):
        Path(self.repo, ".github", "local-checks.toml").write_text(
            CONFIG + '\n[[checks]]\nname = "after"\nrun = ["true"]\npaths = ["**"]\nstage = "post-commit"\n'
        )
        real_run = subprocess.run
        for failure in (OSError("git gone"), subprocess.TimeoutExpired(["git", "log"], 30)):
            with self.subTest(failure=type(failure).__name__):

                def no_git_log(argv, *args, _failure=failure, **kwargs):
                    if argv[:1] == ["git"] and "log" in argv:
                        raise _failure
                    return real_run(argv, *args, **kwargs)

                with mock.patch.object(rc.subprocess, "run", side_effect=no_git_log):
                    code, out = self.refresh(writes_index=True)
                self.assertEqual(code, 0)
                self.assertIn("FAIL base-ast-sync-commit", out)
                self.assertIn("git log failed", out)
                self.assertIn("PASS after", out)


class SharedCheckTest(unittest.TestCase):
    def test_runner_uses_the_shared_function(self):
        self.assertIs(rc.base_index_age_ok, base_index.base_index_age_ok)


if __name__ == "__main__":
    unittest.main()
