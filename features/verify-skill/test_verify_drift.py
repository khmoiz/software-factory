"""Tests for verify_drift.py: a row whose source path is gone fails.
Run: python3 -m unittest discover features/verify-skill"""

import contextlib
import importlib.util
import io
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("verify_drift", os.path.join(HERE, "verify_drift.py"))
assert _spec is not None and _spec.loader is not None
verify_drift = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(verify_drift)

sys.path.insert(0, os.path.join(HERE, "..", "..", "agent-review-gate", "scripts", "tests"))
from sandbox import SandboxTestCase  # noqa: E402

SKILL = """# verify-app

## Feature map

| Feature | User | Agent | Proof | Oldest | Fixture | Source path |
|---|---|---|---|---|---|---|
| Pages | keys | `app` | page | old | f | `src/main.rs` |
| Json | flag | `app --json` | json | old | f | `{path}` |

## Other
| x | y |
"""


class VerifyDriftTest(SandboxTestCase):
    def run_check(self, second_path):
        repo = os.path.join(self.sandbox, "app")
        os.makedirs(os.path.join(repo, "src"))
        os.makedirs(os.path.join(repo, "skills", "verify-app"))
        open(os.path.join(repo, "src", "main.rs"), "w").close()
        with open(os.path.join(repo, "skills", "verify-app", "SKILL.md"), "w") as f:
            f.write(SKILL.format(path=second_path))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = verify_drift.main([repo])
        return code, out.getvalue()

    def test_existing_paths_pass(self):
        code, out = self.run_check("src/main.rs")
        self.assertEqual(code, 0, out)

    def test_missing_path_fails_with_that_path(self):
        code, out = self.run_check("src/gone.rs")
        self.assertEqual(code, 1)
        self.assertIn("src/gone.rs", out)
        self.assertIn("Json", out)

    def test_template_has_five_steps_and_map(self):
        with open(os.path.join(HERE, "SKILL.md")) as f:
            text = f.read()
        for head in (
            "## 1. Launch",
            "## 2. Health",
            "## 3. Drive",
            "## 4. Evidence",
            "## 5. Cleanup",
            "## Feature map",
        ):
            self.assertIn(head, text)
        self.assertIn("| Oldest input shape | Fixture | Source path |", text)


if __name__ == "__main__":
    unittest.main()
