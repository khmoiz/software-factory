import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import check_versions  # noqa: E402

MISE = '[tools]\n"aqua:gitleaks/gitleaks" = "8.30.1"\n"aqua:astral-sh/ruff" = "0.17.6"\n'


class CheckVersionsTest(unittest.TestCase):
    def run_repo(self, workflow):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "mise.toml").write_text(MISE)
            (root / ".github/workflows").mkdir(parents=True)
            (root / ".github/workflows/ci.yml").write_text(workflow)
            return check_versions.problems(root)

    def test_matching_versions_pass(self):
        wf = "env:\n  GITLEAKS_VERSION: 8.30.1\n"
        self.assertEqual(self.run_repo(wf), [])

    def test_gitleaks_env_mismatch_fails(self):
        wf = "env:\n  GITLEAKS_VERSION: 8.18.0\n"
        found = self.run_repo(wf)
        self.assertEqual(len(found), 1)
        self.assertIn("gitleaks 8.18.0 != mise.toml 8.30.1", found[0])

    def test_version_input_of_tool_action_is_checked(self):
        wf = "steps:\n  - uses: astral-sh/ruff-action@abc # v1\n    with:\n      version: 0.1.0\n"
        self.assertIn("ruff 0.1.0 != mise.toml 0.17.6", self.run_repo(wf)[0])

    def test_mise_version_input_is_not_a_tool(self):
        wf = "steps:\n  - uses: jdx/mise-action@abc # v5\n    with:\n      version: 2025.1.0\n"
        self.assertEqual(self.run_repo(wf), [])

    def test_expressions_are_skipped(self):
        wf = "env:\n  GITLEAKS_VERSION: ${{ steps.v.outputs.version }}\n"
        self.assertEqual(self.run_repo(wf), [])

    def test_main_returns_1_on_drift_and_0_when_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".github/workflows").mkdir(parents=True)
            self.assertEqual(check_versions.main(["x", tmp]), 1)  # no mise.toml
            (root / "mise.toml").write_text(MISE)
            (root / ".github/workflows/a.yml").write_text("env:\n  GITLEAKS_VERSION: 8.30.1\n")
            self.assertEqual(check_versions.main(["x", tmp]), 0)
            (root / ".github/workflows/a.yml").write_text("env:\n  GITLEAKS_VERSION: 9.0.0\n")
            self.assertEqual(check_versions.main(["x", tmp]), 1)


if __name__ == "__main__":
    unittest.main()
