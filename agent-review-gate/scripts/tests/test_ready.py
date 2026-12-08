"""Tests for ready.py: one fixture per #170 example class, with a fake gh. Run: python3 -m unittest discover agent-review-gate/scripts/tests"""

import json
import os
import subprocess
import sys

from sandbox import SandboxTestCase

HERE = os.path.dirname(os.path.abspath(__file__))
READY = os.path.join(HERE, "..", "ready.py")
FAKE_GH = os.path.join(HERE, "fixtures", "fake_gh")
ISSUE = {"body": "## Acceptance\n- [ ] f returns 2\n", "state": "OPEN"}
GOOD_BODY = "Closes #5\n\n- Done: f returns 2. Checked: python3 -m unittest test_mod\n"
OLD_MOD = "def f():\n    return 1\n"
NEW_MOD = "def f():\n    return 2\n\n\ndef g():\n    return 3\n"
FAILS_ON_BASE = "import unittest\nimport mod\n\n\nclass T(unittest.TestCase):\n    def test_f_returns_2(self):\n        self.assertEqual(mod.f(), 2)\n"
ERRORS_ON_BASE = FAILS_ON_BASE + "\n    def test_g_returns_3(self):\n        self.assertEqual(mod.g(), 3)\n"


class ReadyTests(SandboxTestCase):
    def git(self, *args):
        return subprocess.run(
            ["git", "-C", self.repo, *args], capture_output=True, text=True, check=True, env=self.env
        ).stdout

    def write(self, name, text):
        with open(os.path.join(self.repo, name), "w", encoding="utf-8") as f:
            f.write(text)

    def run_ready(self, test_text, body=GOOD_BODY):
        """Base commit on main with mod.f() == 1; the PR head changes mod and adds test_mod.py."""
        self.env = self.sandbox_env(PATH=FAKE_GH + os.pathsep + os.environ["PATH"], FAKE_GH_DIR=self.sandbox)
        self.env.update(
            GIT_AUTHOR_NAME="t", GIT_COMMITTER_NAME="t", GIT_AUTHOR_EMAIL="t@x.test", GIT_COMMITTER_EMAIL="t@x.test"
        )
        self.env.pop("PYTHONPATH", None)
        self.repo = os.path.join(self.sandbox, "repo")
        os.makedirs(self.repo)
        self.git("init", "-q", "-b", "main")
        self.write("mod.py", OLD_MOD)
        self.git("add", "mod.py")
        self.git("commit", "-qm", "base")
        self.git("checkout", "-qb", "feat")
        self.write("mod.py", NEW_MOD)
        self.write("test_mod.py", test_text)
        self.git("add", "mod.py", "test_mod.py")
        self.git("commit", "-qm", "head")
        view = {
            "title": "feat: f returns 2",
            "body": body,
            "baseRefName": "main",
            "headRefOid": self.git("rev-parse", "HEAD").strip(),
        }
        files = {
            "view.json": json.dumps(view),
            "diff.txt": self.git("diff", "main", "HEAD"),
            "issue.json": json.dumps(ISSUE),
        }
        for name, text in files.items():
            with open(os.path.join(self.sandbox, name), "w", encoding="utf-8") as f:
                f.write(text)
        cmd = [sys.executable, READY, "o/r", "7", "--worktree", self.repo]
        return subprocess.run(cmd, capture_output=True, text=True, env=self.env, timeout=300)

    def test_clean_pr_exits_0(self):
        res = self.run_ready(FAILS_ON_BASE)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("o/r#7: ready", res.stdout)

    def test_literal_fixture_email_names_file_and_fix(self):
        addr = "me" + "@" + "corp.io"  # built at run time: no literal address in this file
        res = self.run_ready(FAILS_ON_BASE + f"\nOWNER = '{addr}'\n")
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("NOT READY email: literal address in an added line of test_mod.py", res.stdout)
        self.assertIn("Fix: use an address at a reserved domain", res.stdout)

    def test_private_data_in_added_line_names_guard_and_fix(self):
        sid = "local-" + "a" * 32  # a Hermes session id shape, built at run time: no literal in this file
        res = self.run_ready(FAILS_ON_BASE + f"\nSESSION = '{sid}'\n")
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("NOT READY private guard: hermes-session-id line", res.stdout)
        self.assertIn("Fix: replace the real value with synthetic data; merge_when_green blocks it.", res.stdout)

    def test_subtest_that_fails_on_base_reads_as_fail_not_error(self):
        sub = "\n    def test_sub(self):\n        for x in (1,):\n            with self.subTest(x=x):\n                self.assertEqual(mod.f(), 2)\n"
        res = self.run_ready(FAILS_ON_BASE + sub)
        self.assertEqual(res.returncode, 0, res.stdout)
        self.assertNotIn("test_sub", res.stdout)

    def test_body_without_issue_link_names_fix(self):
        res = self.run_ready(FAILS_ON_BASE, body="- Done: f returns 2. Checked: unittest\n")
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("NOT READY pr-body: no issue link. Fix: add `Closes #N`", res.stdout)

    def test_test_that_errors_on_base_names_fix(self):
        res = self.run_ready(ERRORS_ON_BASE)
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("test_mod.py::test_g_returns_3 ERRORs on", res.stdout)
        self.assertIn("Fix: call code that exists on the base", res.stdout)
        self.assertNotIn("test_f_returns_2", res.stdout)  # it FAILs on base, as it must
