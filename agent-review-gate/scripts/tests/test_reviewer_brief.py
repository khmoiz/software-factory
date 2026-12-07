"""The reviewer brief makes a reviewer prove a claim with a run, not a reading.
Run: python3 -m unittest discover agent-review-gate/scripts/tests"""

import os
import unittest

BRIEF = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "templates", "reviewer-brief.md")


class RunProofTest(unittest.TestCase):
    def setUp(self):
        with open(BRIEF) as f:
            self.text = f.read()

    def test_checked_line_needs_a_command(self):
        # A/B on loopview PR 405: 6 of 6 reviewers wrote "Checked:" from a reading and missed a known bug.
        self.assertIn("Checked: <command> gives <result>.", self.text)
        self.assertIn("Reading the code is not a check.", self.text)

    def test_the_brief_asks_for_the_oldest_input_shape(self):
        self.assertIn("oldest shape", self.text)

    def test_focus_is_a_start_not_a_stop(self):
        self.assertNotIn("Stop when your role focus is checked", self.text)
        self.assertIn("The focus is where you start", self.text)


if __name__ == "__main__":
    unittest.main()
