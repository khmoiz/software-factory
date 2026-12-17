import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import status  # noqa: E402

PROTECTED = '{"required_status_checks": {"contexts": ["secrets / gitleaks", "drift"]}, "allow_force_pushes": {"enabled": false}, "allow_deletions": {"enabled": false}}'  # noqa: E501
SETTINGS = """
branches:
  - name: main
    protection:
      required_status_checks:
        strict: true
        contexts: ["secrets / gitleaks", "drift"]
      allow_force_pushes: false
      allow_deletions: false
"""


def gh_reply(stdout="", stderr="", code=0):
    return subprocess.CompletedProcess(["gh"], code, stdout=stdout, stderr=stderr)


def fake_gh(routes):
    """routes maps a substring of the gh args to a CompletedProcess."""

    def run(cmd, capture_output=True, text=True):
        joined = " ".join(cmd)
        for key, reply in routes.items():
            if key in joined:
                return reply
        raise AssertionError(f"unexpected gh call: {joined}")

    return run


def row_routes(protection, settings):
    return {
        "branches/main/protection": protection,
        "contents/.github/settings.yml": settings,
        "dependabot/alerts": gh_reply("2\n"),
        "code-scanning/alerts": gh_reply("0\n"),
        "secret-scanning/alerts": gh_reply("1\n"),
        "run list": gh_reply('[{"conclusion": "success", "status": "completed"}]'),
    }


@unittest.skipIf(status.yaml is None, "PyYAML not installed")
class StatusRowTest(unittest.TestCase):
    def test_full_row(self):
        routes = row_routes(gh_reply(PROTECTED), gh_reply(SETTINGS))
        with mock.patch.object(status.subprocess, "run", side_effect=fake_gh(routes)):
            row = status.status_row("khmoiz/job-hunter", "none yet")
        self.assertEqual(
            row,
            ["khmoiz/job-hunter", "none yet", "y", "secrets / gitleaks,drift", "ok", "2", "0", "1", "success"],
        )

    def test_unprotected_branch_is_n(self):
        routes = {
            "branches/main/protection": gh_reply(code=1, stderr="gh: Branch not protected (HTTP 404)"),
            "alerts": gh_reply("0\n"),
            "run list": gh_reply("[]"),
        }
        with mock.patch.object(status.subprocess, "run", side_effect=fake_gh(routes)):
            prot, checks = status.protection("khmoiz/loopview")
        self.assertEqual((prot, checks), ("n", "-"))

    def test_403_and_404_cells_are_na(self):
        forbidden = gh_reply(code=1, stderr="gh: Resource not accessible by integration (HTTP 403)")
        missing = gh_reply(code=1, stderr="gh: Not Found (HTTP 404)")
        routes = {
            "branches/main/protection": forbidden,
            "contents/.github/settings.yml": missing,
            "dependabot/alerts": missing,
            "code-scanning/alerts": forbidden,
            "secret-scanning/alerts": missing,
            "run list": missing,
        }
        with mock.patch.object(status.subprocess, "run", side_effect=fake_gh(routes)):
            row = status.status_row("khmoiz/job-hunter", "self")
        self.assertEqual(row, ["khmoiz/job-hunter", "self", "n/a", "n/a", "n/a", "n/a", "n/a", "n/a", "n/a"])

    def test_alert_counts_sum_across_pages(self):
        routes = {"dependabot/alerts": gh_reply("100\n3\n")}
        with mock.patch.object(status.subprocess, "run", side_effect=fake_gh(routes)):
            self.assertEqual(status.alert_count("khmoiz/loopview", "dependabot/alerts"), "103")

    def test_no_drift_run_is_none(self):
        with mock.patch.object(status.subprocess, "run", side_effect=fake_gh({"run list": gh_reply("[]")})):
            self.assertEqual(status.drift_result("khmoiz/loopview"), "none")


@unittest.skipIf(status.yaml is None, "PyYAML not installed")
class SettingsCellTest(unittest.TestCase):
    def cell(self, protection, settings=None):
        routes = {
            "branches/main/protection": protection,
            "contents/.github/settings.yml": settings or gh_reply(SETTINGS),
        }
        with mock.patch.object(status.subprocess, "run", side_effect=fake_gh(routes)):
            return status.settings_cell("khmoiz/job-hunter")

    def test_matching_live_settings_are_ok(self):
        self.assertEqual(self.cell(gh_reply(PROTECTED)), "ok")

    def test_missing_check_is_drift(self):
        live = '{"required_status_checks": {"contexts": ["drift"]}, "allow_force_pushes": {"enabled": false}, "allow_deletions": {"enabled": false}}'  # noqa: E501
        self.assertEqual(self.cell(gh_reply(live)), "drift: required checks")

    def test_force_push_and_delete_drift_are_named(self):
        live = '{"required_status_checks": {"contexts": ["secrets / gitleaks", "drift"]}, "allow_force_pushes": {"enabled": true}, "allow_deletions": {"enabled": true}}'  # noqa: E501
        self.assertEqual(self.cell(gh_reply(live)), "drift: allow_force_pushes, allow_deletions")

    def test_unprotected_branch_drifts(self):
        unprotected = gh_reply(code=1, stderr="gh: Branch not protected (HTTP 404)")
        self.assertEqual(self.cell(unprotected), "drift: required checks")

    def test_no_settings_file_is_na(self):
        missing = gh_reply(code=1, stderr="gh: Not Found (HTTP 404)")
        self.assertEqual(self.cell(gh_reply(PROTECTED), missing), "n/a")


class RegistryTest(unittest.TestCase):
    def test_projects_file_lists_the_repos_with_baselines(self):
        projects = {p["repo"]: p["baseline"] for p in status.load_projects()}
        self.assertEqual(
            projects,
            {
                "khmoiz/ai-lms": "v0.16.0",
                "khmoiz/loopview": "none yet",
                "khmoiz/software-factory": "self",
                "khmoiz/job-hunter": "none yet",
                "khmoiz/monk": "none yet",
            },
        )

    def test_render_aligns_columns(self):
        text = status.render([["a/b", "v1", "y", "x", "ok", "0", "0", "0", "success"]])
        lines = text.splitlines()
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith("repo"))
        self.assertEqual(lines[0].index("protected"), lines[1].index("y"))
        self.assertEqual(lines[0].index("baseline"), lines[1].index("v1"))
        self.assertEqual(lines[0].index("settings"), lines[1].index("ok"))


if __name__ == "__main__":
    unittest.main()
