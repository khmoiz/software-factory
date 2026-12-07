"""The reviewer brief makes a reviewer prove a claim with a run, not a reading.
Run: python3 -m unittest discover agent-review-gate/scripts/tests"""

import os
import unittest

BRIEF = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "templates", "reviewer-brief.md")


from sandbox import SandboxTestCase  # noqa: E402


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

    def test_new_inputs_are_run_without_them(self):
        # A/B re-run: the run rule alone found the PR 405 bug 0 of 3; with this input list rule, 3 of 3 (narrow focus kept).
        with open(BRIEF) as f:
            text = f.read()
        self.assertIn("list every input the diff newly reads", text)
        self.assertIn("Run at least one input that lacks the newest of them.", text)

    def test_brief_names_the_verify_skill(self):
        # Issue #101: each agent found alone how to launch the app and build fixtures.
        with open(BRIEF) as f:
            text = f.read()
        self.assertIn("`skills/verify-<repo>/SKILL.md`, use it for the run proof", text)
        for placeholder in ("{pr}", "{repo}", "{role}"):
            self.assertIn(placeholder, text)


if __name__ == "__main__":
    unittest.main()
