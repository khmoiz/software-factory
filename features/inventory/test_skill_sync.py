"""Tests for skill_sync.py: the newer side wins per file, equal files stay, nothing is deleted."""

import hashlib
import io
import json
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


class LastSyncedRecordTest(SkillSyncTest):
    """The record, not mtime, decides once a file has been synced."""

    def _record(self, files):
        state = self.home / ".local/state/software-factory/skill_sync.json"
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text(json.dumps({k: hashlib.sha256(v.encode()).hexdigest() for k, v in files.items()}))

    def test_live_only_change_goes_to_repo_even_if_repo_commit_is_newer(self):
        self._write(self.repo / "SKILL.md", "base", mtime=OLD)
        self._commit(OLD + 5000)  # squash-merge time is later than the live edit
        self._record({"foo/SKILL.md": "base"})
        self._write(self.live / "SKILL.md", "edit", mtime=OLD)
        self.assertEqual(self._run(), "foo/SKILL.md: live->repo\n")
        self.assertEqual((self.repo / "SKILL.md").read_text(), "edit")

    def test_repo_only_change_goes_to_live_even_if_live_mtime_is_newer(self):
        self._write(self.live / "SKILL.md", "base", mtime=OLD)
        self._write(self.repo / "SKILL.md", "base", mtime=OLD)
        self._commit(OLD)
        self._record({"foo/SKILL.md": "base"})
        self._write(self.repo / "SKILL.md", "merged", mtime=OLD)
        self._commit(OLD + 5000)
        self._write(self.live / "SKILL.md", "base", mtime=OLD + 9000)
        self.assertEqual(self._run(), "foo/SKILL.md: repo->live\n")
        self.assertEqual((self.live / "SKILL.md").read_text(), "merged")

    def test_both_changed_is_conflict_no_write(self):
        self._record({"foo/SKILL.md": "base"})
        self._write(self.live / "SKILL.md", "live edit", mtime=OLD + 9000)
        self._write(self.repo / "SKILL.md", "repo edit", mtime=OLD)
        self._commit(OLD)
        out = io.StringIO()
        with redirect_stdout(out):
            rc = skill_sync.main(home=self.home, root=self.root, argv=[])
        self.assertEqual(rc, 1)
        self.assertEqual(
            out.getvalue(),
            "CONFLICT foo/SKILL.md: both changed since the last sync; merge by hand\n",
        )
        self.assertEqual((self.live / "SKILL.md").read_text(), "live edit")
        self.assertEqual((self.repo / "SKILL.md").read_text(), "repo edit")

    def test_first_run_without_record_uses_time_rule_and_writes_record(self):
        self._write(self.repo / "SKILL.md", "old", mtime=OLD)
        self._commit(OLD)
        self._write(self.live / "SKILL.md", "new", mtime=OLD + 100)
        state = self.home / ".local/state/software-factory/skill_sync.json"
        self.assertFalse(state.exists())
        self.assertEqual(self._run(), "foo/SKILL.md: live->repo\n")
        self.assertEqual(json.loads(state.read_text()), {"foo/SKILL.md": _sha(self.repo / "SKILL.md")})


class SymlinkEscapeTest(SkillSyncTest):
    """A symlink inside a skill must not let the sync read or write outside the skill roots."""

    def _outside(self, name, text):
        path = self.tmp / "outside" / name
        path.parent.mkdir(exist_ok=True)
        self._write(path, text, mtime=OLD)
        return path

    def test_symlinked_folder_in_live_writes_nothing_outside(self):
        victim = self._outside("x.md", "outside")
        os.symlink(victim.parent, self.live / "linked")
        self._write(self.repo / "linked" / "x.md", "repo", mtime=OLD)
        self._write(self.repo / "SKILL.md", "a", mtime=OLD)
        self._commit(OLD + 5000)  # repo newer: the old rule copies repo over the outside file
        self._write(self.live / "SKILL.md", "a", mtime=OLD)
        out = self._run()
        self.assertIn(f"SKIP {self.live / 'linked' / 'x.md'}: outside the skill root", out)
        self.assertEqual(victim.read_text(), "outside")

    def test_symlinked_folder_in_repo_writes_nothing_outside(self):
        victim = self._outside("x.md", "outside")
        os.symlink(victim.parent, self.repo / "linked")
        self._write(self.repo / "SKILL.md", "a", mtime=OLD)
        self._commit(OLD)  # live newer: the old rule copies live through the link
        self._write(self.live / "linked" / "x.md", "live", mtime=OLD + 100)
        self._write(self.live / "SKILL.md", "a", mtime=OLD)
        self._run()
        self.assertEqual(victim.read_text(), "outside")

    def test_destination_symlink_to_outside_is_refused(self):
        victim = self._outside("victim.md", "outside")
        self._write(self.live / "x.md", "live", mtime=OLD)
        os.symlink(victim, self.repo / "x.md")  # destination for the live->repo copy
        self._write(self.repo / "SKILL.md", "a", mtime=OLD)
        self._write(self.live / "SKILL.md", "a", mtime=OLD)
        self._commit(OLD)
        out = self._run()
        self.assertIn(f"SKIP {self.repo / 'x.md'}: outside the skill root", out)
        self.assertEqual(victim.read_text(), "outside")

    def test_hard_link_to_outside_is_not_written(self):
        # review of #160: copyfile wrote into the shared inode, so the outside file changed too
        victim = self._outside("victim.md", "outside")
        os.link(victim, self.repo / "x.md")
        self._write(self.live / "x.md", "live")
        self._write(self.repo / "SKILL.md", "a", mtime=OLD)
        self._write(self.live / "SKILL.md", "a", mtime=OLD)
        os.utime(self.repo / "x.md", (OLD, OLD))
        self._commit(OLD)
        self._run()
        self.assertEqual(victim.read_text(), "outside")

    def test_planted_temp_symlink_can_not_take_the_write(self):
        # review of #164: a symlink at the old fixed temp name sent the write outside the roots
        victim = self._outside("victim.md", "outside")
        for name in (".x.md.sync-tmp", getattr(skill_sync, "TMP_PREFIX", ".skill-sync-tmp-") + "x"):
            os.symlink(victim, self.repo / name)
        self._write(self.repo / "x.md", "old", mtime=OLD)
        self._write(self.live / "x.md", "live")
        self._write(self.repo / "SKILL.md", "a", mtime=OLD)
        self._write(self.live / "SKILL.md", "a", mtime=OLD)
        self._commit(OLD)
        self._run()
        self.assertEqual(victim.read_text(), "outside")
        self.assertEqual((self.repo / "x.md").read_text(), "live")

    def test_leftover_temp_file_is_not_synced(self):
        self._write(self.live / (getattr(skill_sync, "TMP_PREFIX", ".skill-sync-tmp-") + "abc"), "junk")
        self._write(self.repo / "SKILL.md", "a", mtime=OLD)
        self._write(self.live / "SKILL.md", "a", mtime=OLD)
        self._commit(OLD)
        self.assertNotIn(getattr(skill_sync, "TMP_PREFIX", ".skill-sync-tmp-"), self._run())


def _sha(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


if __name__ == "__main__":
    unittest.main()
