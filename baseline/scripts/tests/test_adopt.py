import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import adopt  # noqa: E402

FAKE_SHA = "a" * 40


def fake_run(cmd, cwd=None, check=True, text=True, capture_output=True):
    """Stand-in for subprocess.run: fakes the clone dir and gh/git answers."""
    if cmd[:3] == ["gh", "repo", "clone"]:
        Path(cmd[4]).mkdir(parents=True)
        out = ""
    elif cmd[:2] == ["gh", "api"]:
        out = FAKE_SHA
    elif cmd[:3] == ["git", "rev-parse", "--abbrev-ref"]:
        out = "main"
    elif cmd[:2] == ["gh", "pr"]:
        out = "https://github.com/x/y/pull/1"
    else:
        out = ""
    return subprocess.CompletedProcess(cmd, 0, stdout=out + "\n", stderr="")


class ValidateRepoTest(unittest.TestCase):
    def test_accepts_owner_repo(self):
        self.assertEqual(adopt.validate_repo("khmoiz/job-hunter"), "khmoiz/job-hunter")

    def test_rejects_bad_names(self):
        for bad in ["noslash", "a/b/c", "-bad/x", "own er/x", "owner/..", "owner/", "/repo", "o;rm/x", "o/x y"]:
            with self.subTest(name=bad), self.assertRaises(ValueError):
                adopt.validate_repo(bad)


class DryRunTest(unittest.TestCase):
    def test_dry_run_lists_files_and_runs_no_commands(self):
        with mock.patch.object(adopt.subprocess, "run") as run, mock.patch("builtins.print") as printed:
            self.assertEqual(adopt.main(["khmoiz/loopview", "--dry-run"]), 0)
        run.assert_not_called()
        lines = [c.args[0] for c in printed.call_args_list]
        self.assertIn("  mise.toml", lines)
        self.assertIn("  .github/dependabot.yml", lines)
        self.assertIn("  .github/settings.yml", lines)
        self.assertIn("  .github/workflows/drift.yml", lines)
        self.assertIn("  .github/workflows/secrets.yml", lines)

    def test_dry_run_still_validates_name(self):
        with mock.patch.object(adopt.subprocess, "run") as run:
            self.assertEqual(adopt.main(["not-a-repo", "--dry-run"]), 1)
        run.assert_not_called()


class AdoptRunTest(unittest.TestCase):
    def test_pushes_only_the_adopt_branch_and_opens_one_pr(self):
        with mock.patch.object(adopt.subprocess, "run", side_effect=fake_run) as run:
            self.assertEqual(adopt.main(["khmoiz/job-hunter"]), 0)
        cmds = [c.args[0] for c in run.call_args_list]
        pushes = [c for c in cmds if c[:2] == ["git", "push"]]
        self.assertEqual(pushes, [["git", "push", "-u", "origin", adopt.BRANCH]])
        self.assertNotIn("main", pushes[0])
        prs = [c for c in cmds if c[:2] == ["gh", "pr"]]
        self.assertEqual(len(prs), 1)
        self.assertEqual(prs[0][prs[0].index("--base") + 1], "main")

    def test_callers_get_the_factory_sha(self):
        written = {}

        real_write = Path.write_text

        def spy(self, data, *a, **k):
            if "/.github/workflows/" in str(self):
                written[self.name] = data
            return real_write(self, data, *a, **k)

        with (
            mock.patch.object(adopt.subprocess, "run", side_effect=fake_run),
            mock.patch.object(Path, "write_text", spy),
        ):
            adopt.main(["khmoiz/job-hunter"])
        self.assertTrue(written)
        for text in written.values():
            self.assertIn(FAKE_SHA, text)
            self.assertNotIn(adopt.PLACEHOLDER_SHA, text)


if __name__ == "__main__":
    unittest.main()
