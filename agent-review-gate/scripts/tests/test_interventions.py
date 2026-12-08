"""Tests for intervention lines in pr_report.py and intervene.sh. Run: python3 -m unittest discover agent-review-gate/scripts/tests"""

import contextlib
import io
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

import pr_report  # noqa: E402
from test_pr_report import comment, meta  # noqa: E402

INTERVENE = os.path.join(HERE, "..", "intervene.sh")


def summary(comments):
    return pr_report.summarise(meta(), list(comments), [], [], [])


class InterventionTests(unittest.TestCase):
    def test_each_kind_is_counted(self):
        for kind in pr_report.INTERVENTION_KINDS:
            with self.subTest(kind=kind):
                s = summary([comment(1, f"Orchestrator: intervention {kind}: fixed a test")])
                self.assertEqual(s["interventions"][kind], 1)
                self.assertEqual(sum(s["interventions"].values()), 1)

    def test_bad_kind_is_not_counted_and_warning_names_kinds(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            s = summary([comment(1, "Orchestrator: intervention bogus: reason")])
        self.assertEqual(sum(s["interventions"].values()), 0)
        self.assertIn("bogus", err.getvalue())
        self.assertIn("hand-merge", err.getvalue())

    def test_old_override_line_counts_as_override(self):
        s = summary([comment(1, "Orchestrator: gate override accepted risk")])
        self.assertEqual(s["interventions"]["override"], 1)
        self.assertEqual(sum(s["interventions"].values()), 1)

    def test_non_member_intervention_is_not_counted(self):
        s = summary([comment(1, "Orchestrator: intervention fix: x", association="NONE")])
        self.assertEqual(sum(s["interventions"].values()), 0)

    def test_member_and_collaborator_count(self):
        s = summary(
            [
                comment(1, "Orchestrator: intervention rebase: x", association="MEMBER"),
                comment(2, "Orchestrator: intervention rebase: y", association="COLLABORATOR"),
            ]
        )
        self.assertEqual(s["interventions"]["rebase"], 2)


class InterveneScriptTests(unittest.TestCase):
    def test_bad_kind_is_refused_and_error_names_the_list(self):
        r = subprocess.run(
            ["bash", INTERVENE, "khmoiz/software-factory", "1", "bogus", "reason"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 2)
        for kind in pr_report.INTERVENTION_KINDS:
            self.assertIn(kind, r.stderr)


if __name__ == "__main__":
    unittest.main()
