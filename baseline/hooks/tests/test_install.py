import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import install  # noqa: E402

RUN = Path("/opt/checks/run_checks.py")


def git(cwd, *args):
    subprocess.run(
        ["git", "-c", "user.email=t@example.com", "-c", "user.name=t", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name) / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q")
        self.hooks = self.repo / ".git" / "hooks"

    def tearDown(self):
        self.tmp.cleanup()

    def test_writes_stubs_that_call_run_checks(self):
        install.install(self.repo, run_path=RUN)
        pre_commit = (self.hooks / "pre-commit").read_text()
        pre_push = (self.hooks / "pre-push").read_text()
        self.assertIn(f"exec python3 {RUN} pre-commit\n", pre_commit)
        self.assertIn(f'exec python3 {RUN} pre-push "$1"', pre_push)
        self.assertTrue(os.access(self.hooks / "pre-push", os.X_OK))

    def test_refuses_to_overwrite_foreign_hook(self):
        self.hooks.mkdir(exist_ok=True)
        (self.hooks / "pre-commit").write_text("#!/bin/sh\necho mine\n")
        with self.assertRaisesRegex(install.InstallError, "--force"):
            install.install(self.repo, run_path=RUN)
        self.assertEqual((self.hooks / "pre-commit").read_text(), "#!/bin/sh\necho mine\n")
        self.assertFalse((self.hooks / "pre-push").exists())  # nothing written on refusal

    def test_force_replaces_foreign_hook(self):
        self.hooks.mkdir(exist_ok=True)
        (self.hooks / "pre-commit").write_text("#!/bin/sh\necho mine\n")
        install.install(self.repo, force=True, run_path=RUN)
        self.assertIn(install.MARK, (self.hooks / "pre-commit").read_text())

    def test_reinstall_over_own_stub_is_fine(self):
        install.install(self.repo, run_path=RUN)
        install.install(self.repo, run_path=RUN)

    def test_worktree_installs_into_common_dir(self):
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "init")
        wt = Path(self.tmp.name) / "wt"
        git(self.repo, "worktree", "add", "-q", str(wt), "-b", "feat")
        install.install(wt, run_path=RUN)
        self.assertTrue((self.repo / ".git" / "hooks" / "pre-push").exists())

    def test_relative_hooks_path_is_used(self):
        git(self.repo, "config", "core.hooksPath", ".githooks")
        install.install(self.repo, run_path=RUN)
        self.assertIn(install.MARK, (self.repo / ".githooks" / "pre-push").read_text())
        self.assertFalse((self.hooks / "pre-push").exists())

    def test_absolute_hooks_path_is_used_from_worktree(self):
        target = Path(self.tmp.name) / "shared-hooks"
        git(self.repo, "config", "core.hooksPath", str(target))
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "init")
        wt = Path(self.tmp.name) / "wt"
        git(self.repo, "worktree", "add", "-q", str(wt), "-b", "feat")
        install.install(wt, run_path=RUN)
        self.assertIn(install.MARK, (target / "pre-commit").read_text())

    def test_unreadable_config_is_an_error(self):
        with mock.patch.object(
            install.subprocess,
            "run",
            side_effect=[
                subprocess.CompletedProcess([], 0, stdout=".git\n", stderr=""),
                subprocess.CompletedProcess([], 128, stdout="", stderr="fatal: bad config"),
            ],
        ):
            with self.assertRaisesRegex(install.InstallError, "bad config"):
                install.hooks_dir(self.repo)


if __name__ == "__main__":
    unittest.main()
