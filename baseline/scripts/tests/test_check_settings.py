import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import check_settings as cs  # noqa: E402

SETTINGS = """
branches:
  - name: main
    protection:
      required_status_checks:
        contexts: ["secrets / gitleaks", "build"]
"""


@unittest.skipIf(cs.yaml is None, "PyYAML not installed")
class CheckSettings(unittest.TestCase):
    def test_match(self):
        live = {
            "protection": {"enabled": True, "required_status_checks": {"contexts": ["build", "secrets / gitleaks"]}}
        }
        self.assertEqual(cs.diff(cs.wanted(SETTINGS, "main"), cs.live(live)), [])

    def test_missing_check_is_drift(self):
        live = {"protection": {"enabled": True, "required_status_checks": {"contexts": ["build"]}}}
        self.assertEqual(len(cs.diff(cs.wanted(SETTINGS, "main"), cs.live(live))), 1)

    def test_unprotected_is_drift(self):
        out = cs.diff(cs.wanted(SETTINGS, "main"), cs.live({"protection": {"enabled": False}}))
        self.assertTrue(any(line.startswith("protected") for line in out))

    def test_bad_repo_name_exits(self):
        with self.assertRaises(SystemExit):
            cs.main(["not a repo"])


if __name__ == "__main__":
    unittest.main()
