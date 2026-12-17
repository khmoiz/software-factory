"""The baseline PR template must equal the repo's own template, so adopt.py copies a template that passes the pr-body check."""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
REPO_TEMPLATE = ROOT / ".github" / "pull_request_template.md"
BASELINE_TEMPLATE = ROOT / "baseline" / "templates" / "pull_request_template.md"


class PullRequestTemplateTest(unittest.TestCase):
    def test_baseline_template_equals_repo_template(self):
        self.assertEqual(
            BASELINE_TEMPLATE.read_text(),
            REPO_TEMPLATE.read_text(),
            "baseline/templates/pull_request_template.md differs from .github/pull_request_template.md",
        )


if __name__ == "__main__":
    unittest.main()
