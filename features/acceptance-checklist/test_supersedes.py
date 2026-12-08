"""Tests for the Supersedes line check. Run: python3 -m unittest discover -s features/acceptance-checklist -p 'test_*.py'"""

import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pr_acceptance as pa  # noqa: E402


class SupersedesTest(unittest.TestCase):
    def test_valid_line_passes(self):
        self.assertEqual(pa.supersedes_problems("Supersedes: #12 Reason: conflict\n"), [])

    def test_each_reason_passes(self):
        for reason in ("conflict", "stale", "scope", "other"):
            self.assertEqual(pa.supersedes_problems(f"Supersedes: #3 Reason: {reason}"), [])

    def test_bad_reason_names_valid_forms(self):
        problems = pa.supersedes_problems("Supersedes: #12 Reason: whatever")
        self.assertEqual(len(problems), 1)
        self.assertIn("conflict|stale|scope|other", problems[0])

    def test_missing_reason_fails(self):
        self.assertEqual(len(pa.supersedes_problems("Supersedes: #12")), 1)

    def test_reason_on_next_line_fails(self):
        self.assertEqual(len(pa.supersedes_problems("Supersedes: #12\nReason: stale")), 1)

    def test_comment_line_is_ignored(self):
        self.assertEqual(pa.supersedes_problems("<!-- Supersedes: #N Reason: stale -->"), [])


if __name__ == "__main__":
    unittest.main()
