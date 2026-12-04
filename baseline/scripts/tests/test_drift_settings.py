"""Tests for the 'Check live settings' step in .github/workflows/reusable-drift.yml.

The step body is pulled out of the workflow and run in bash in a scratch git repo.
check_settings.py is a stub that prints CHECKED. The pip install line is replaced with `true`.
"""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parents[3] / ".github" / "workflows" / "reusable-drift.yml"
REAL_GIT = shutil.which("git") or "git"
SETTINGS = "required_status_checks: []\n"


def step_script():
    lines = WORKFLOW.read_text().splitlines()
    start = lines.index("      - name: Check live settings against settings.yml")
    run = lines.index("        run: |", start)
    body = []
    for line in lines[run + 1 :]:
        if line.strip() and not line.startswith("          "):
            break
        body.append(line[10:])
    return "\n".join(body).replace("python3 -m pip install", "true #")


def git(*args, cwd):
    subprocess.run([REAL_GIT, *args], cwd=cwd, check=True, capture_output=True, text=True)


class DriftSettingsStepTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="drift-", dir=os.environ.get("TMPDIR")))
        self.origin = self.tmp / "origin"
        self.work = self.tmp / "work"
        self.bin = self.tmp / "bin"
        self.runner_temp = self.tmp / "runner"
        for d in (self.origin, self.bin, self.runner_temp):
            d.mkdir()
        git("init", "-q", "-b", "main", str(self.origin), cwd=self.tmp)
        (self.origin / ".github").mkdir()
        (self.origin / ".github" / "settings.yml").write_text(SETTINGS)
        git("add", ".github/settings.yml", cwd=self.origin)
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init", cwd=self.origin)
        git("clone", "-q", str(self.origin), str(self.work), cwd=self.tmp)
        stub = self.work / "factory" / "baseline" / "scripts"
        stub.mkdir(parents=True)
        (stub / "check_settings.py").write_text("print('CHECKED')\n")
        (self.work / ".github" / "settings.yml").write_text(SETTINGS)
        self.script = self.tmp / "step.sh"
        self.script.write_text(step_script())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_step(self, base_ref="", ref_name="main", shim_show_fails=False):
        if shim_show_fails:
            self.bin.mkdir(exist_ok=True)
            shim = self.bin / "git"
            shim.write_text(
                "#!/bin/sh\n"
                'if [ "$1" = show ]; then echo "fatal: unable to read blob" >&2; exit 128; fi\n'
                f'exec "{REAL_GIT}" "$@"\n'
            )
            shim.chmod(0o755)
        env = {
            "PATH": f"{self.bin}:{os.environ['PATH']}",
            "HOME": str(self.tmp),
            "RUNNER_TEMP": str(self.runner_temp),
            "GITHUB_REPOSITORY": "khmoiz/example",
            "BASE_REF": base_ref,
            "DEFAULT_BRANCH": "main",
            "REF_NAME": ref_name,
        }
        proc = subprocess.run(
            ["bash", "-e", "-o", "pipefail", str(self.script)],
            cwd=self.work,
            env=env,
            capture_output=True,
            text=True,
        )
        return proc.returncode, proc.stdout + proc.stderr

    def test_push_to_default_branch_checks_settings(self):
        code, out = self.run_step(base_ref="", ref_name="main")
        self.assertEqual(code, 0, out)
        self.assertIn("CHECKED", out)

    def test_push_to_non_default_branch_skips_settings(self):
        code, out = self.run_step(base_ref="", ref_name="feature/x")
        self.assertEqual(code, 0, out)
        self.assertNotIn("CHECKED", out)
        self.assertIn("non-default branch", out)

    def test_pr_with_settings_on_base_checks_settings(self):
        code, out = self.run_step(base_ref="main", ref_name="7/merge")
        self.assertEqual(code, 0, out)
        self.assertIn("CHECKED", out)

    def test_pr_base_without_settings_skips(self):
        git("rm", "-q", ".github/settings.yml", cwd=self.origin)
        git(
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@t",
            "commit",
            "-qm",
            "rm",
            "--",
            ".github/settings.yml",
            cwd=self.origin,
        )
        code, out = self.run_step(base_ref="main", ref_name="7/merge")
        self.assertEqual(code, 0, out)
        self.assertNotIn("CHECKED", out)
        self.assertIn("no .github/settings.yml. Skipping", out)

    def test_git_show_failure_on_existing_file_fails_the_step(self):
        code, out = self.run_step(base_ref="main", ref_name="7/merge", shim_show_fails=True)
        self.assertNotEqual(code, 0, out)
        self.assertNotIn("Skipping", out)
        self.assertNotIn("CHECKED", out)


if __name__ == "__main__":
    unittest.main()
