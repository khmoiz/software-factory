"""Tests for the scratch-clone step of cleanup_merged.sh: merged or closed PRs lose their folder, open ones keep it.
Uses real PRs of khmoiz/software-factory: #127 is merged, #129 is open. Needs gh sign-in.
Run: python3 -m unittest discover agent-review-gate/scripts/tests"""

import os
import shutil
import stat
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "cleanup_merged.sh")


class ScratchCleanupTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.repo = os.path.join(self.root, "repo")
        self.parent = os.path.join(self.root, "wt")
        self.scratch = os.path.join(self.root, "scratch")
        self.trash = os.path.join(self.root, "trash")
        for d in (self.repo, self.parent, self.scratch, self.trash):
            os.makedirs(d)
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        # A stand-in for trash: move the folder into a temp trash dir.
        self.trash_cmd = os.path.join(self.root, "fake-trash")
        with open(self.trash_cmd, "w") as f:
            f.write(f'#!/bin/sh\nmv "$1" "{self.trash}/"\n')
        os.chmod(self.trash_cmd, os.stat(self.trash_cmd).st_mode | stat.S_IXUSR)

    def tearDown(self):
        self.tmp.cleanup()

    def make_clone(self, name, crate=False):
        path = os.path.join(self.scratch, name)
        os.makedirs(os.path.join(path, "target", "debug"))
        with open(os.path.join(path, "target", "debug", "artifact"), "w") as f:
            f.write("build output")
        if crate:
            with open(os.path.join(path, "Cargo.toml"), "w") as f:
                f.write('[package]\nname = "fake"\nversion = "0.1.0"\nedition = "2021"\n')
            os.makedirs(os.path.join(path, "src"))
            open(os.path.join(path, "src", "lib.rs"), "w").close()
        return path

    def run_cleanup(self):
        env = dict(os.environ, PR_SCRATCH=self.scratch, TRASH_CMD=self.trash_cmd)
        result = subprocess.run(["bash", SCRIPT, self.repo, self.parent], env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_merged_clone_loses_folder_and_build_output(self):
        merged = self.make_clone("pr-software-factory-127", crate=True)
        self.run_cleanup()
        self.assertFalse(os.path.exists(merged), "merged PR #127 scratch clone is still in scratch")
        self.assertTrue(os.path.exists(os.path.join(self.trash, "pr-software-factory-127")))
        if shutil.which("cargo"):
            # cargo clean ran before the move, so the build output is gone from the trashed copy too.
            self.assertFalse(os.path.exists(os.path.join(self.trash, "pr-software-factory-127", "target")))

    def test_merged_clone_with_role_suffix_is_removed(self):
        self.make_clone("pr-software-factory-127-alignment")
        self.run_cleanup()
        self.assertFalse(os.path.exists(os.path.join(self.scratch, "pr-software-factory-127-alignment")))

    def test_open_pr_and_unparsable_name_are_kept(self):
        open_clone = self.make_clone("pr-software-factory-129", crate=True)
        odd = self.make_clone("pr-nonumber")
        self.run_cleanup()
        self.assertTrue(os.path.exists(open_clone), "open PR #129 scratch clone was removed")
        self.assertTrue(os.path.exists(odd), "unparsable name was removed")
        self.assertEqual(os.listdir(self.trash), [])


if __name__ == "__main__":
    unittest.main()
