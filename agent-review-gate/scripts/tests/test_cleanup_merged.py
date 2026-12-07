"""Tests for the scratch-clone step of cleanup_merged.sh: merged or closed PRs lose their folder, open ones,
failed lookups, unparsable names and symlinks keep it. A fake gh on PATH answers by PR number, so no test calls
the real GitHub. Run: python3 -m unittest discover agent-review-gate/scripts/tests"""

import os
import shutil
import stat
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "cleanup_merged.sh")

# gh pr view <n> ...: $3 is the PR number. 101 merged, 102 open, 103 closed, anything else fails.
FAKE_GH = """#!/bin/sh
case "$3" in
  101) echo MERGED ;;
  102) echo OPEN ;;
  103) echo CLOSED ;;
  *) echo "gh: lookup failed" >&2; exit 1 ;;
esac
"""


def make_exec(path, text):
    with open(path, "w") as f:
        f.write(text)
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)


class ScratchCleanupTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.repo = os.path.join(self.root, "repo")
        self.parent = os.path.join(self.root, "wt")
        self.scratch = os.path.join(self.root, "scratch")
        self.trash = os.path.join(self.root, "trash")
        self.bin = os.path.join(self.root, "bin")
        for d in (self.repo, self.parent, self.scratch, self.trash, self.bin):
            os.makedirs(d)
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        # Fake gh first on PATH: the test never reaches the real one.
        make_exec(os.path.join(self.bin, "gh"), FAKE_GH)
        # A stand-in for trash: move the folder into a temp trash dir.
        self.trash_cmd = os.path.join(self.root, "fake-trash")
        make_exec(self.trash_cmd, f'#!/bin/sh\nmv "$1" "{self.trash}/"\n')

    def tearDown(self):
        self.tmp.cleanup()

    def make_clone(self, name, crate=False, base=None):
        path = os.path.join(base or self.scratch, name)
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
        env = dict(
            os.environ,
            PATH=self.bin + os.pathsep + os.environ["PATH"],
            PR_SCRATCH=self.scratch,
            TRASH_CMD=self.trash_cmd,
        )
        result = subprocess.run(["bash", SCRIPT, self.repo, self.parent], env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_merged_clone_loses_folder_and_build_output(self):
        merged = self.make_clone("pr-software-factory-101", crate=True)
        self.run_cleanup()
        self.assertFalse(os.path.exists(merged), "merged PR 101 scratch clone is still in scratch")
        trashed = os.path.join(self.trash, "pr-software-factory-101")
        self.assertTrue(os.path.exists(trashed))
        if shutil.which("cargo"):
            # cargo clean ran before the move, so the build output is gone from the trashed copy too.
            self.assertFalse(os.path.exists(os.path.join(trashed, "target")))

    def test_merged_clone_with_role_suffix_is_removed(self):
        self.make_clone("pr-software-factory-101-alignment")
        self.run_cleanup()
        self.assertFalse(os.path.exists(os.path.join(self.scratch, "pr-software-factory-101-alignment")))

    def test_closed_pr_clone_is_removed(self):
        self.make_clone("pr-software-factory-103")
        self.run_cleanup()
        self.assertFalse(os.path.exists(os.path.join(self.scratch, "pr-software-factory-103")))

    def test_open_pr_and_unparsable_name_are_kept(self):
        open_clone = self.make_clone("pr-software-factory-102", crate=True)
        odd = self.make_clone("pr-nonumber")
        self.run_cleanup()
        self.assertTrue(os.path.exists(open_clone), "open PR 102 scratch clone was removed")
        self.assertTrue(os.path.exists(odd), "unparsable name was removed")
        self.assertEqual(os.listdir(self.trash), [])

    def test_failed_gh_lookup_keeps_clone(self):
        kept = self.make_clone("pr-software-factory-104", crate=True)
        self.run_cleanup()
        self.assertTrue(os.path.exists(kept), "clone was removed although the PR lookup failed")
        self.assertTrue(os.path.exists(os.path.join(kept, "target")))

    def test_symlink_to_folder_outside_scratch_survives(self):
        outside_root = os.path.join(self.root, "outside")
        os.makedirs(outside_root)
        outside = self.make_clone("pr-software-factory-101", crate=True, base=outside_root)
        link = os.path.join(self.scratch, "pr-software-factory-101")
        os.symlink(outside, link)
        self.run_cleanup()
        self.assertTrue(os.path.islink(link), "symlink in scratch was removed")
        self.assertTrue(
            os.path.exists(os.path.join(outside, "target", "debug", "artifact")),
            "target folder behind the symlink was deleted",
        )
        self.assertEqual(os.listdir(self.trash), [])


if __name__ == "__main__":
    unittest.main()
