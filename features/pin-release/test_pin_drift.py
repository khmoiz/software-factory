"""Tests for pin_drift.py: drift check and factory-ref bump on temp repos.
Run: python3 -m unittest discover -s features/pin-release -p 'test_*.py'"""

import contextlib
import importlib.util
import io
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "agent-review-gate", "scripts", "tests"))

_spec = importlib.util.spec_from_file_location("pin_drift", os.path.join(HERE, "pin_drift.py"))
assert _spec is not None and _spec.loader is not None
pin_drift = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pin_drift)

from sandbox import SandboxTestCase  # noqa: E402

OLD = "5e76a050914b6a09cb548ae0f3ffdf03be039ecc"
NEW = "d3e001c4b241306cb80589adeb2bf476948ee715"
CHECKOUT = "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1  # v7.0.1"

TRIAGE = f"""name: triage
jobs:
  t:
    steps:
      - uses: {CHECKOUT}
        with:
          ref: ${{{{ github.event.pull_request.base.sha }}}}
      - uses: {CHECKOUT}
        with:
          repository: khmoiz/software-factory
          ref: {OLD} # v0.11.1
          path: gate
"""

DRIFT_CALLER = f"""name: drift
jobs:
  drift:
    uses: khmoiz/software-factory/.github/workflows/reusable-drift.yml@{OLD}  # v0.11.1
"""


class RepoListTest(SandboxTestCase):
    def test_repos_lists_only_repos_on_a_release(self):
        out = io.StringIO()
        with tempfile.NamedTemporaryFile("w", suffix=".toml") as f, contextlib.redirect_stdout(out):
            for repo, baseline in (("o/a", "v0.16.0"), ("o/b", "none yet"), ("o/c", "self")):
                f.write(f'[[project]]\nrepo = "{repo}"\nbaseline = "{baseline}"\n')
            f.flush()
            self.assertEqual(pin_drift.main([f.name, "--repos"]), 0)
        self.assertEqual(out.getvalue(), '["o/a"]\n')


class PinDriftTest(SandboxTestCase):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = os.path.join(self.tmp.name, "repo")
        self.wf = os.path.join(self.repo, ".github", "workflows")
        os.makedirs(self.wf)

    def test_bump_brings_the_report_workflow_of_the_release(self):
        self.write("pr-report.yml", TRIAGE)
        with contextlib.redirect_stdout(io.StringIO()):
            pin_drift.main([self.repo, "--bump", "--sha", NEW, "--tag", "v9.9.9"])
        text = self.read("pr-report.yml")
        self.assertIn("workflow_run:", text)
        self.assertIn(f"ref: {NEW}  # v9.9.9", text)
        self.assertNotIn("0" * 40, text)

    def test_repo_without_workflows_moves_its_local_checks_pin(self):
        os.rmdir(self.wf)
        path = os.path.join(self.repo, ".github", "local-checks.toml")
        with open(path, "w") as f:
            f.write(f'factory_ref = "{OLD}"  # v0.11.1\n')
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(pin_drift.main([self.repo, "--bump", "--sha", NEW, "--tag", "v9.9.9"]), 0)
            self.assertEqual(pin_drift.main([self.repo]), 0)
        with open(path) as f:
            self.assertEqual(f.read(), f'factory_ref = "{NEW}"  # v9.9.9\n')

    def write(self, name, text):
        with open(os.path.join(self.wf, name), "w") as f:
            f.write(text)

    def read(self, name):
        with open(os.path.join(self.wf, name)) as f:
            return f.read()

    def drift(self, *extra):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = pin_drift.main([self.repo, *extra])
        return code, out.getvalue()

    def test_one_factory_ref_passes(self):
        self.write("triage.yml", TRIAGE)
        self.write("drift.yml", DRIFT_CALLER)
        code, out = self.drift()
        self.assertEqual(code, 0)
        self.assertIn(OLD, out)

    def test_two_factory_refs_fail_with_both(self):
        self.write("triage.yml", TRIAGE)
        self.write("drift.yml", DRIFT_CALLER.replace(OLD, NEW))
        code, out = self.drift()
        self.assertEqual(code, 1)
        self.assertIn(OLD, out)
        self.assertIn(NEW, out)

    def test_base_sha_ref_is_not_a_factory_ref(self):
        self.write("triage.yml", TRIAGE)
        code, out = self.drift()
        self.assertEqual(code, 0)
        self.assertNotIn("github.event", out)

    def test_bump_changes_every_factory_ref_to_new_tag(self):
        self.write("triage.yml", TRIAGE)
        self.write("drift.yml", DRIFT_CALLER)
        code, _ = self.drift("--bump", "--sha", NEW, "--tag", "v0.12.0")
        self.assertEqual(code, 0)
        for name in ("triage.yml", "drift.yml"):
            text = self.read(name)
            self.assertNotIn(OLD, text)
            self.assertIn(NEW, text)
            self.assertIn("# v0.12.0", text)
        self.assertIn("base.sha", self.read("triage.yml"))
        code, _ = self.drift()
        self.assertEqual(code, 0)

    def write_toml(self, text):
        os.makedirs(os.path.join(self.repo, ".github"), exist_ok=True)
        with open(os.path.join(self.repo, ".github", "local-checks.toml"), "w") as f:
            f.write(text)

    def read_toml(self):
        with open(os.path.join(self.repo, ".github", "local-checks.toml")) as f:
            return f.read()

    def test_factory_ref_in_local_checks_is_drift(self):
        self.write("triage.yml", TRIAGE)
        self.write_toml(f'factory_ref = "{NEW}"  # v0.12.0\n')
        code, out = self.drift()
        self.assertEqual(code, 1)
        self.assertIn(OLD, out)
        self.assertIn(NEW, out)

    def test_bump_sets_local_checks_factory_ref(self):
        self.write("triage.yml", TRIAGE)
        self.write_toml(f'factory_ref = "{OLD}"  # v0.11.1\n[[checks]]\nname = "x"\n')
        code, _ = self.drift("--bump", "--sha", NEW, "--tag", "v0.12.0")
        self.assertEqual(code, 0)
        self.assertEqual(self.read_toml(), f'factory_ref = "{NEW}"  # v0.12.0\n[[checks]]\nname = "x"\n')
        code, _ = self.drift()
        self.assertEqual(code, 0)

    def test_repo_without_local_checks_is_unchanged(self):
        self.write("triage.yml", TRIAGE)
        code, _ = self.drift("--bump", "--sha", NEW, "--tag", "v0.12.0")
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(os.path.join(self.repo, ".github", "local-checks.toml")))

    def test_dry_run_writes_nothing(self):
        self.write("triage.yml", TRIAGE)
        before = self.read("triage.yml")
        code, out = self.drift("--bump", "--sha", NEW, "--tag", "v0.12.0", "--dry-run")
        self.assertEqual(code, 0)
        self.assertEqual(self.read("triage.yml"), before)
        self.assertIn(NEW, out)


if __name__ == "__main__":
    unittest.main()
