"""Tests for brief_drift.py: two equal temp copies pass, two different copies fail at the first different line.
Run: python3 -m unittest discover agent-review-gate/scripts/tests"""

import contextlib
import importlib.util
import io
import os
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
DRIFT = os.path.join(HERE, "..", "brief_drift.py")

_spec = importlib.util.spec_from_file_location("brief_drift", DRIFT)
assert _spec is not None and _spec.loader is not None
brief_drift = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(brief_drift)


from sandbox import SandboxTestCase  # noqa: E402


class DriftCheckTest(SandboxTestCase):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = os.path.join(self.tmp.name, "repo.md")
        self.live = os.path.join(self.tmp.name, "live.md")

    def tearDown(self):
        self.tmp.cleanup()

    def run_check(self, repo_text, live_text):
        with open(self.repo, "w") as f:
            f.write(repo_text)
        with open(self.live, "w") as f:
            f.write(live_text)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = brief_drift.main(["--repo", self.repo, "--live", self.live])
        return code, out.getvalue()

    def test_equal_copies_pass(self):
        code, out = self.run_check("line one\nline two\n", "line one\nline two\n")
        self.assertEqual(code, 0)
        self.assertIn("OK", out)

    def test_different_copies_fail_with_first_different_line(self):
        code, out = self.run_check("line one\nline two\nline three\n", "line one\nLINE TWO\nline three\n")
        self.assertEqual(code, 1)
        self.assertIn("line 2", out)
        self.assertIn("line two", out)
        self.assertIn("LINE TWO", out)

    def test_missing_live_copy_fails(self):
        with open(self.repo, "w") as f:
            f.write("x\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = brief_drift.main(["--repo", self.repo, "--live", os.path.join(self.tmp.name, "absent.md")])
        self.assertEqual(code, 1)

    def test_write_copies_repo_to_live(self):
        with open(self.repo, "w") as f:
            f.write("new\n")
        with contextlib.redirect_stdout(io.StringIO()):
            code = brief_drift.main(["--repo", self.repo, "--live", self.live, "--write"])
        self.assertEqual(code, 0)
        with open(self.live) as f:
            self.assertEqual(f.read(), "new\n")


if __name__ == "__main__":
    unittest.main()
