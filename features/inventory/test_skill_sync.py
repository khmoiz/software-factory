"""Tests for skill_sync.py: the newer side wins per file, equal files stay, nothing is deleted."""

import io
import os
import pathlib
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

import skill_sync

OLD = 1577836800  # 2020-01-01
GIT_ENV = {
    **os.environ,
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@t",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@t",
}


def _git(root, *args, date=None):
    env = dict(GIT_ENV)
    if date:
        env["GIT_COMMITTER_DATE"] = env["GIT_AUTHOR_DATE"] = f"@{date}"
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, env=env)


class SkillSyncTest(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.home = self.tmp / "home"
        self.root = self.tmp / "repo"
        self.root.mkdir()
        _git(self.root, "init", "-q")
        self.live = self.home / ".hermes/skills/cat/foo"
        self.repo = self.root / "skills/foo"
        self.live.mkdir(parents=True)
        self.repo.mkdir(parents=True)

    def _write(self, path, text, mtime=None):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        if mtime is not None:
            os.utime(path, (mtime, mtime))

    def _commit(self, date):
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "-q", "-m", "x", date=date)

    def _run(self, dry_run=False):
        out = io.StringIO()
        with redirect_stdout(out):
            skill_sync.main(home=self.home, root=self.root, argv=["--dry-run"] if dry_run else [])
        return out.getvalue()

    def test_newer_live_goes_to_repo(self):
        self._write(self.repo / "SKILL.md", "old", mtime=OLD)
        self._commit(OLD)
        self._write(self.live / "SKILL.md", "new", mtime=OLD + 100)
        self.assertEqual(self._run(dry_run=True), "foo/SKILL.md: live->repo\n")
        self.assertEqual((self.repo / "SKILL.md").read_text(), "old")
        self._run()
        self.assertEqual((self.repo / "SKILL.md").read_text(), "new")

    def test_newer_repo_goes_to_live(self):
        self._write(self.live / "SKILL.md", "old", mtime=OLD)
        self._write(self.repo / "SKILL.md", "new")
        self._commit(int(os.path.getmtime(self.root)) + 1000)
        self.assertEqual(self._run(), "foo/SKILL.md: repo->live\n")
        self.assertEqual((self.live / "SKILL.md").read_text(), "new")

    def test_equal_files_untouched(self):
        self._write(self.repo / "SKILL.md", "same", mtime=OLD)
        self._commit(OLD)
        self._write(self.live / "SKILL.md", "same", mtime=OLD + 100)
        self.assertEqual(self._run(), "")

    def test_never_deletes(self):
        self._write(self.repo / "SKILL.md", "a", mtime=OLD)
        self._write(self.repo / "extra.md", "e", mtime=OLD)
        self._commit(OLD)
        self._write(self.live / "SKILL.md", "a", mtime=OLD)
        self._run()
        self.assertTrue((self.repo / "extra.md").exists())

    def test_symlink_not_copied(self):
        secret = self.tmp / "secret.txt"
        secret.write_text("token")
        self._write(self.repo / "SKILL.md", "a", mtime=OLD)
        self._commit(OLD)
        self._write(self.live / "SKILL.md", "a", mtime=OLD)
        os.symlink(secret, self.live / "leak.md")
        out = self._run()
        self.assertIn("foo/leak.md: skipped symlink", out)
        self.assertFalse((self.repo / "leak.md").exists())
        self.assertFalse((self.repo / "leak.md").is_symlink())

    def test_duplicate_skill_name_refused(self):
        other = self.home / ".hermes/skills/dup/foo"
        self._write(other / "SKILL.md", "x")
        self._write(self.live / "SKILL.md", "a", mtime=OLD)
        self._write(self.repo / "SKILL.md", "a", mtime=OLD)
        self._commit(OLD)
        err = io.StringIO()
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = skill_sync.main(home=self.home, root=self.root, argv=[])
        self.assertEqual(rc, 1)
        self.assertIn(str(self.live), err.getvalue())
        self.assertIn(str(other), err.getvalue())
        self.assertEqual(out.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
