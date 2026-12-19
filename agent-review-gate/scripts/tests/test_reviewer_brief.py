"""The reviewer brief makes a reviewer prove a claim with a run, not a reading.
Run: python3 -m unittest discover agent-review-gate/scripts/tests"""

import os
import unittest

BRIEF = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "templates", "reviewer-brief.md")


import sys  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(BRIEF), "..", "scripts"))

import gate  # noqa: E402
from sandbox import SandboxTestCase  # noqa: E402
from test_pr_report import comment  # noqa: E402


class CauseModelLineTest(unittest.TestCase):
    def test_verdict_in_brief_format_gives_cause_and_model(self):
        # Round 1 of PR 117: the brief had no Cause or Model line, so records got cause 'other' and model null.
        with open(BRIEF) as f:
            text = f.read()
        self.assertIn(
            "\nCause: <one tag: missed-item, wrong-data, failed-run, security, process, scope, test-gap, other>.", text
        )
        self.assertIn("\nModel: <the model you run on, e.g. claude-haiku-5-5>.", text)
        body = "Software dev: CHANGES\nCause: wrong-data\nModel: claude-haiku-5-5\nB: a.rs:1 bad. Fix: fix it."
        cause, models = gate.verdict_facts([comment(1, body)])
        self.assertEqual(cause, "wrong-data")
        self.assertEqual(models, {"software dev": "claude-haiku-5-5"})


class RunProofTest(SandboxTestCase):
    def test_checked_line_needs_a_bounded_run(self):
        # A/B on loopview PR 405: 6 of 6 reviewers wrote "Checked:" from a reading and missed a known bug.
        with open(BRIEF) as f:
            text = f.read()
        for rule in (
            "Checked: <command> gives <result>.",
            "Reading the code is not a check.",
            "oldest or smallest shape",
            "at most 2 times",
            "load skill `ponytail` with skill_view",
            "A run that fails on setup",
            "Round 2+: run again only the commands for your earlier blockers.",
        ):
            self.assertIn(rule, text)

    def test_clone_is_ready_and_home_is_set_per_command(self):
        # Issue 110: the clone is ready before the reviewer starts, so the first command is the proof run.
        # #103: a shell-wide HOME broke gh auth, so HOME goes on the command under test only.
        with open(BRIEF) as f:
            text = f.read()
        self.assertIn("the clone is ready", text)
        self.assertIn("Your first command is the proof run.", text)
        self.assertIn("set HOME in scratch only on the command under test, never for the shell or gh.", text)

    def test_new_inputs_are_run_without_them(self):
        # A/B re-run: the run rule alone found the PR 405 bug 0 of 3; with this input list rule, 3 of 3 (narrow focus kept).
        with open(BRIEF) as f:
            text = f.read()
        self.assertIn("list every input the diff newly reads", text)
        self.assertIn("Run at least one input that lacks the newest of them.", text)

    def test_a_finding_needs_a_proof(self):
        # Issue 226: the owner asked for facts only. A finding with no proof is a guess.
        skill_copy = os.path.join(
            os.path.dirname(BRIEF), "..", "..", "skills", "pr-review-gate", "templates", "reviewer-brief.md"
        )
        for path in (BRIEF, skill_copy):
            with open(path) as f:
                text = f.read()
            for rule in (
                "report a blocker or a follow-up only when you proved it.",
                "The proof is a command with its result, or the `file:line` of this PR that shows the fault.",
                '"probably", "seems", "might" and "I suspect" mark a guess.',
                'write it under "Not checked:" with the reason, or leave it out.',
            ):
                self.assertIn(rule, text)

    def test_brief_names_the_verify_skill(self):
        # Issue #101: each agent found alone how to launch the app and build fixtures.
        with open(BRIEF) as f:
            text = f.read()
        self.assertIn("`skills/verify-<repo>/SKILL.md`, use it for the run proof", text)
        for placeholder in ("{pr}", "{repo}", "{role}"):
            self.assertIn(placeholder, text)


if __name__ == "__main__":
    unittest.main()
