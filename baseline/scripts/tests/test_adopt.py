import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import adopt  # noqa: E402

FAKE_SHA = "a" * 40
FAKE_TAG = "v9.9.9"


def fake_run(cmd, cwd=None, check=True, text=True, capture_output=True):
    """Stand-in for subprocess.run: fakes the clone dir and gh/git answers."""
    if cmd[:3] == ["gh", "repo", "clone"]:
        Path(cmd[4]).mkdir(parents=True)
        out = ""
    elif cmd[:2] == ["gh", "api"]:
        out = FAKE_TAG if "releases/latest" in cmd[2] else FAKE_SHA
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
        self.assertIn("  .github/pull_request_template.md", lines)
        self.assertIn("  .github/workflows/drift.yml", lines)
        self.assertIn("  .github/workflows/secrets.yml", lines)
        self.assertIn("  .github/workflows/pr-report.yml", lines)
        self.assertIn("  .github/workflows/triage.yml", lines)
        self.assertIn("  .github/review-rules.toml", lines)

    def test_dry_run_still_validates_name(self):
        with mock.patch.object(adopt.subprocess, "run") as run:
            self.assertEqual(adopt.main(["not-a-repo", "--dry-run"]), 1)
        run.assert_not_called()


class LangTest(unittest.TestCase):
    def dry_run_lines(self, argv):
        with mock.patch("builtins.print") as printed:
            self.assertEqual(adopt.main(["khmoiz/loopview", "--dry-run", *argv]), 0)
        return [c.args[0] for c in printed.call_args_list]

    def test_rust_and_python_add_their_pins(self):
        lines = self.dry_run_lines(["--lang", "rust,python"])
        self.assertIn("  rust-toolchain.toml", lines)
        self.assertIn("  .python-version", lines)

    def test_only_chosen_language_files_are_copied(self):
        lines = self.dry_run_lines(["--lang", "rust"])
        self.assertIn("  rust-toolchain.toml", lines)
        self.assertNotIn("  .python-version", lines)

    def test_no_lang_adds_no_pins(self):
        lines = self.dry_run_lines([])
        self.assertNotIn("  rust-toolchain.toml", lines)
        self.assertNotIn("  .python-version", lines)

    def test_bad_lang_values_are_rejected(self):
        for bad in ["go", "rust,go", "Rust", "rust,"]:
            with self.subTest(lang=bad), mock.patch("sys.stderr"), self.assertRaises(SystemExit) as exit_:
                adopt.main(["khmoiz/loopview", "--lang", bad, "--dry-run"])
            self.assertEqual(exit_.exception.code, 2)

    def test_dependabot_keeps_only_chosen_ecosystems(self):
        text = (adopt.HERE / "templates/dependabot.yml").read_text()
        rust = adopt.keep_langs(text, ["rust"])
        self.assertIn("package-ecosystem: cargo", rust)
        self.assertNotIn("package-ecosystem: pip", rust)
        self.assertIn("package-ecosystem: github-actions", rust)
        self.assertNotIn("# [", rust)
        none = adopt.keep_langs(text, [])
        self.assertNotIn("cargo", none)
        self.assertNotIn("pip", none)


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

    def test_pins_carry_the_version_tag_comment(self):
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
        for name, text in written.items():
            self.assertIn(f"{FAKE_SHA}  # {FAKE_TAG}", text, name)
            self.assertNotIn(f"{FAKE_SHA}  # {FAKE_TAG}  #", text, name)


class StarterRulesTest(unittest.TestCase):
    def test_starter_rules_only_when_repo_has_none(self):
        for has_rules in (False, True):
            with self.subTest(has_rules=has_rules):
                written = []
                real_write = Path.write_text

                def spy(self, data, *a, **k):
                    if str(self).endswith("/.github/review-rules.toml"):
                        written.append(data)
                    return real_write(self, data, *a, **k)

                def run(cmd, **kw):
                    result = fake_run(cmd, **kw)
                    if has_rules and cmd[:3] == ["gh", "repo", "clone"]:
                        (Path(cmd[4]) / ".github").mkdir()
                        (Path(cmd[4]) / ".github/review-rules.toml").open("w").write("mine")
                    return result

                with (
                    mock.patch.object(adopt.subprocess, "run", side_effect=run),
                    mock.patch.object(Path, "write_text", spy),
                ):
                    self.assertEqual(adopt.main(["khmoiz/job-hunter"]), 0)
                if has_rules:
                    self.assertEqual(written, [])
                else:
                    self.assertEqual(len(written), 1)
                    self.assertIn("[levels.S0]", written[0])
                    self.assertIn("[areas]", written[0])


class SettingsCheckTest(unittest.TestCase):
    def test_private_repo_turns_the_settings_check_off(self):
        text = (adopt.HERE / "workflows" / "drift.yml").read_text()
        self.assertIn("check_settings: true", text)
        self.assertIn("check_settings: false", adopt.settings_check(text, private=True))
        self.assertEqual(adopt.settings_check(text, private=False), text)


if __name__ == "__main__":
    unittest.main()
