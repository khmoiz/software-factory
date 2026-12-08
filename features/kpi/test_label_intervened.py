"""Tests for label_intervened.py. Run: python3 -m unittest discover features/kpi"""

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import label_intervened  # noqa: E402


def c(body, assoc="OWNER"):
    return {"body": body, "author_association": assoc, "user": {"login": "o"}}


class LabelIntervenedTests(unittest.TestCase):
    def test_intervention_and_override_lines_select_the_pr_and_others_do_not(self):
        review = {
            1: {"comments": [c("Orchestrator: intervention fix: a test")]},
            2: {"comments": [c("Orchestrator: gate override accepted risk")]},
            3: {"comments": [c("looks good")]},
            4: {"comments": [c("Orchestrator: intervention fix: x", assoc="NONE")]},
        }
        self.assertEqual(label_intervened.intervened(review), [1, 2])


if __name__ == "__main__":
    unittest.main()
