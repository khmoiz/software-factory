"""The reviewer brief makes a reviewer prove a claim with a run, not a reading.
Run: python3 -m unittest discover agent-review-gate/scripts/tests"""

import os
import unittest

BRIEF = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "templates", "reviewer-brief.md")


class RunProofTest(unittest.TestCase):
    def test_checked_line_needs_a_bounded_run(self):
        # A/B on loopview PR 405: 6 of 6 reviewers wrote "Checked:" from a reading and missed a known bug.
        with open(BRIEF) as f:
            text = f.read()
        for rule in (
            "Checked: <command> gives <result>.",
            "Reading the code is not a check.",
            "oldest or smallest shape",
            "at most 2 times",
            "Round 2+: run again only the commands for your earlier blockers.",
        ):
            self.assertIn(rule, text)


if __name__ == "__main__":
    unittest.main()
