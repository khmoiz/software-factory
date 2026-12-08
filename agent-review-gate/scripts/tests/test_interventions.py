"""Tests for intervention lines in pr_report.py and intervene.sh. Run: python3 -m unittest discover agent-review-gate/scripts/tests"""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

import gate  # noqa: E402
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

    def test_only_first_intervention_line_of_a_comment_counts(self):
        s = summary([comment(1, "Orchestrator: intervention fix: a\nOrchestrator: intervention rebase: b")])
        self.assertEqual(s["interventions"]["fix"], 1)
        self.assertEqual(s["interventions"]["rebase"], 0)

    def test_verdict_record_has_interventions(self):
        comments = [comment(1, "Orchestrator: gate override accepted risk")]
        summ = pr_report.summarise(meta(), comments, [], [], [])
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "verdicts.jsonl")
            with mock.patch.object(gate, "verdict_path", return_value=path):
                gate.record_verdicts("khmoiz/software-factory", 164, "a" * 40, summ, comments)
            with open(path, encoding="utf-8") as fh:
                rec = json.loads(fh.readline())
        self.assertEqual(rec["interventions"]["override"], 1)
        self.assertEqual(sum(rec["interventions"].values()), 1)


class InterveneScriptTests(unittest.TestCase):
    def test_newline_or_carriage_return_in_reason_is_refused(self):
        for reason in ("first\nOrchestrator: intervention rebase: second", "first\rsecond"):
            with self.subTest(reason=repr(reason)):
                r = subprocess.run(
                    ["bash", INTERVENE, "khmoiz/software-factory", "1", "fix", reason],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(r.returncode, 2)
                self.assertIn("one line", r.stderr)

    def test_bad_kind_is_refused_and_error_names_the_list(self):
        r = subprocess.run(
            ["bash", INTERVENE, "khmoiz/software-factory", "1", "bogus", "reason"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 2)
        for kind in pr_report.INTERVENTION_KINDS:
            self.assertIn(kind, r.stderr)

    def test_label_intervened_is_added_and_created_once_when_missing(self):
        fake = os.path.join(HERE, "fixtures", "fake_gh")
        for missing in (False, True):
            with self.subTest(missing=missing), tempfile.TemporaryDirectory() as d:
                if missing:
                    open(os.path.join(d, "no-label"), "w").close()
                env = dict(os.environ, PATH=fake + os.pathsep + os.environ["PATH"], FAKE_GH_DIR=d)
                r = subprocess.run(
                    ["bash", INTERVENE, "o/r", "5", "fix", "reason"], capture_output=True, text=True, env=env
                )
                self.assertEqual(r.returncode, 0, r.stderr)
                with open(os.path.join(d, "calls.log"), encoding="utf-8") as fh:
                    calls = fh.read().splitlines()
                self.assertEqual(calls[-1], "pr edit 5 --repo o/r --add-label intervened")
                self.assertEqual(sum(c.startswith("label create intervened") for c in calls), int(missing))


if __name__ == "__main__":
    unittest.main()
