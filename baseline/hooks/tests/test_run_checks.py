import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import run_checks as rc  # noqa: E402

CHECKS = [
    {"name": "fmt", "run": ["cargo", "fmt", "--check"], "paths": ["*.rs"], "stage": "pre-commit"},
    {"name": "gitleaks", "run": ["gitleaks", "git"], "paths": ["**"], "stage": "pre-commit"},
    {"name": "actionlint", "run": ["actionlint"], "paths": [".github/workflows/**"], "stage": "pre-commit"},
    {"name": "clippy", "run": ["cargo", "clippy"], "paths": ["*.rs", "Cargo.*"], "stage": "pre-push"},
    {"name": "test", "run": ["cargo", "test", "--locked"], "paths": ["*.rs", "Cargo.*"], "stage": "pre-push"},
]


def names(checks):
    return [c["name"] for c in checks]


def done(rc_code=0, stdout="", stderr=""):
    return subprocess.CompletedProcess(["x"], rc_code, stdout=stdout, stderr=stderr)


class GlobTests(unittest.TestCase):
    def test_name_pattern_matches_any_depth(self):
        self.assertTrue(rc.path_matches("src/a.rs", "*.rs"))
        self.assertTrue(rc.path_matches("a.rs", "*.rs"))
        self.assertFalse(rc.path_matches("a.md", "*.rs"))
        self.assertTrue(rc.path_matches("crates/x/Cargo.lock", "Cargo.*"))

    def test_slash_pattern_is_anchored(self):
        self.assertTrue(rc.path_matches(".github/workflows/ci.yml", ".github/workflows/**"))
        self.assertFalse(rc.path_matches(".github/ci.yml", ".github/workflows/**"))
        self.assertFalse(rc.path_matches("src/a/b.rs", "src/*.rs"))


class SelectTests(unittest.TestCase):
    def test_stage_filter(self):
        self.assertEqual(names(rc.select(CHECKS, "pre-push", ["src/a.rs"], None)), ["clippy", "test"])
        self.assertEqual(names(rc.select(CHECKS, "pre-commit", ["src/a.rs"], None)), ["fmt", "gitleaks"])

    def test_paths_decide_without_severity(self):
        got = rc.select(CHECKS, "pre-commit", [".github/workflows/ci.yml"], None)
        self.assertEqual(names(got), ["gitleaks", "actionlint"])
        self.assertEqual(rc.select(CHECKS, "pre-push", ["README.md"], "S2"), [])

    def test_s4_and_s3_run_every_check_of_the_stage(self):
        self.assertEqual(names(rc.select(CHECKS, "pre-push", [], "S4")), ["clippy", "test"])
        self.assertEqual(names(rc.select(CHECKS, "pre-commit", ["README.md"], "S3")), ["fmt", "gitleaks", "actionlint"])


class RunTests(unittest.TestCase):
    def test_argv_only_no_shell(self):
        runner = mock.Mock(return_value=done(0))
        ok, _, _ = rc.run_check(CHECKS[0], runner)
        self.assertTrue(ok)
        self.assertEqual(runner.call_args.args[0], ["cargo", "fmt", "--check"])
        self.assertNotIn("shell", runner.call_args.kwargs)

    def test_failure_keeps_output(self):
        ok, _, detail = rc.run_check(CHECKS[0], mock.Mock(return_value=done(1, "diff", "err")))
        self.assertFalse(ok)
        self.assertIn("diff", detail)

    def test_missing_binary_is_a_fail_not_a_crash(self):
        ok, _, detail = rc.run_check(CHECKS[0], mock.Mock(side_effect=FileNotFoundError("nope")))
        self.assertFalse(ok)
        self.assertIn("cannot start cargo", detail)

    def test_parse_pushed_skips_deletions(self):
        z = "0" * 40
        lines = [f"refs/heads/a {'a' * 40} refs/heads/a {z}", f"(delete) {z} refs/heads/b {'b' * 40}"]
        self.assertEqual(rc.parse_pushed(lines), [("a" * 40, "refs/heads/a", z)])

    def test_base_for_new_branch_is_remote_main(self):
        self.assertEqual(rc.base_for("origin", "refs/heads/feat/x", "0" * 40), "origin/main")
        self.assertEqual(rc.base_for("origin", "refs/heads/feat/x", "c" * 40), "origin/feat/x")


class StatusTests(unittest.TestCase):
    def fake_gh(self, auth_rc=0, repo_out='{"nameWithOwner": "khmoiz/x"}'):
        def run(argv, **kw):
            if argv[1] == "auth":
                return done(auth_rc)
            if argv[1] == "repo":
                return done(0, repo_out)
            return done(0)

        return run

    def test_payload(self):
        calls = []
        fake = self.fake_gh()

        def spy(argv, **kw):
            calls.append(argv)
            return fake(argv, **kw)

        with (
            mock.patch.object(rc.shutil, "which", return_value="/usr/bin/gh"),
            mock.patch.object(rc.subprocess, "run", side_effect=spy),
        ):
            rc.post_status("abc123", "success", "2 passed, 0 failed")
        self.assertEqual(
            calls[-1],
            [
                "gh",
                "api",
                "repos/khmoiz/x/statuses/abc123",
                "-f",
                "state=success",
                "-f",
                "context=local/checks",
                "-f",
                "description=2 passed, 0 failed",
            ],
        )

    def test_missing_gh_fails(self):
        with mock.patch.object(rc.shutil, "which", return_value=None), mock.patch.object(rc.subprocess, "run") as run:
            with self.assertRaisesRegex(rc.HookError, "gh not found"):
                rc.post_status("abc", "success", "x")
            run.assert_not_called()

    def test_not_logged_in_fails(self):
        with (
            mock.patch.object(rc.shutil, "which", return_value="/usr/bin/gh"),
            mock.patch.object(rc.subprocess, "run", side_effect=self.fake_gh(auth_rc=1)),
        ):
            with self.assertRaisesRegex(rc.HookError, "not logged in"):
                rc.post_status("abc", "success", "x")


class TriageTests(unittest.TestCase):
    def test_level_from_json(self):
        with mock.patch.object(rc.subprocess, "run", return_value=done(0, json.dumps({"level": "S2"}))):
            self.assertEqual(rc.triage_level("origin/main", "t.py"), "S2")

    def test_failure_runs_all(self):
        out = io.StringIO()
        with mock.patch.object(rc.subprocess, "run", return_value=done(2, "", "bad rules")), redirect_stdout(out):
            self.assertEqual(rc.triage_level("origin/main", "t.py"), "S4")
        self.assertIn("running all checks", out.getvalue())


class LoadTests(unittest.TestCase):
    def test_bad_stage_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.toml"
            path.write_text('[[checks]]\nname = "a"\nrun = ["x"]\npaths = ["*"]\nstage = "always"\n')
            with self.assertRaisesRegex(rc.HookError, "stage must be"):
                rc.load_checks(path)

    def test_shell_string_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.toml"
            path.write_text('[[checks]]\nname = "a"\nrun = "cargo fmt"\npaths = ["*"]\nstage = "pre-push"\n')
            with self.assertRaisesRegex(rc.HookError, "argv"):
                rc.load_checks(path)


if __name__ == "__main__":
    unittest.main()
