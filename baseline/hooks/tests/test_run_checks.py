import io
import json
import subprocess
import sys
import tempfile
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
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

    def test_diff_base_uses_remote_sha_from_stdin(self):
        with mock.patch.object(rc, "git", side_effect=AssertionError("no git call")):
            self.assertEqual(rc.diff_base("origin", "b" * 40, "c" * 40), "c" * 40)

    def test_diff_base_new_branch_is_merge_base_with_default(self):
        calls = []

        def fake(*args):
            calls.append(args)
            return "origin/main\n" if args[0] == "symbolic-ref" else "mb1234\n"

        with mock.patch.object(rc, "git", side_effect=fake):
            self.assertEqual(rc.diff_base("origin", "b" * 40, "0" * 40), "mb1234")
        self.assertEqual(calls[1], ("merge-base", "origin/main", "b" * 40))

    def test_default_branch_falls_back_to_main(self):
        with mock.patch.object(rc, "git", side_effect=rc.HookError("no origin/HEAD")):
            self.assertEqual(rc.default_branch("origin"), "origin/main")


SHA = "a" * 40
NO_COMMIT = "gh: No commit found for SHA: " + SHA + " (HTTP 422)"


def fake_git(*args):
    if "--show-toplevel" in args:
        return "/repo\n"
    if args[0] == "rev-parse":
        return "/repo/.git\n"
    if args[0] == "remote":
        return "git@github.com:khmoiz/x.git\n"
    return "src/a.rs\n"


class PrePushTests(unittest.TestCase):
    def run_pre_push(self, ok=True, gh_problem=None):
        popen = mock.Mock()
        with (
            mock.patch.object(rc, "git", side_effect=fake_git),
            mock.patch.object(rc.os, "chdir"),
            mock.patch.object(rc.os.path, "isfile", side_effect=lambda p: p == rc.CONFIG),
            mock.patch.object(rc, "load_checks", return_value=CHECKS),
            mock.patch.object(rc, "gh_ready", return_value=gh_problem),
            mock.patch.object(rc, "run_check", return_value=(ok, 0.0, "boom")),
            mock.patch.object(rc.subprocess, "Popen", popen),
            mock.patch.object(rc.subprocess, "run") as run,
            mock.patch("builtins.open", mock.mock_open()),
            mock.patch("sys.stdin", io.StringIO(f"refs/heads/a {SHA} refs/heads/a {'0' * 40}\n")),
            redirect_stdout(io.StringIO()),
        ):
            code = rc.main(["pre-push", "origin"])
        return code, popen, run

    def test_spawns_poster_and_skips_inline_gh(self):
        code, popen, run = self.run_pre_push(ok=True)
        self.assertEqual(code, 0)
        popen.assert_called_once()
        self.assertEqual(
            popen.call_args.args[0],
            [sys.executable, rc.SELF, "post-status", "khmoiz/x", SHA, "success", "2 passed, 0 failed"],
        )
        self.assertTrue(popen.call_args.kwargs["start_new_session"])
        run.assert_not_called()

    def test_failed_check_still_blocks(self):
        code, popen, _ = self.run_pre_push(ok=False)
        self.assertEqual(code, 1)
        self.assertEqual(popen.call_args.args[0][5:], ["failure", "0 passed, 2 failed"])

    def test_gh_missing_blocks_push_before_spawn(self):
        code, popen, _ = self.run_pre_push(gh_problem="gh is not installed; install gh and run gh auth login")
        self.assertEqual(code, 1)
        popen.assert_not_called()

    def test_gh_not_logged_in_blocks_push(self):
        code, popen, _ = self.run_pre_push(gh_problem="gh is not logged in; run gh auth login")
        self.assertEqual(code, 1)
        popen.assert_not_called()

    def test_gh_ready_reports_missing_and_logged_out(self):
        with mock.patch.object(rc.subprocess, "run", side_effect=FileNotFoundError("gh")):
            self.assertIn("not installed", rc.gh_ready())
        with mock.patch.object(rc.subprocess, "run", return_value=done(1, "", "not logged in")):
            self.assertIn("not logged in", rc.gh_ready())
        with mock.patch.object(rc.subprocess, "run", return_value=done(0)) as run:
            self.assertIsNone(rc.gh_ready())
        self.assertEqual(run.call_args.args[0], ["gh", "auth", "status"])


class PostStatusTests(unittest.TestCase):
    def test_payload(self):
        with mock.patch.object(rc.subprocess, "run", return_value=done(0)) as run, redirect_stdout(io.StringIO()):
            rc.post_status("khmoiz/x", "abc123", "success", "2 passed, 0 failed")
        self.assertEqual(
            run.call_args.args[0],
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

    def test_retries_422_then_succeeds(self):
        with (
            mock.patch.object(rc.subprocess, "run", side_effect=[done(1, "", NO_COMMIT), done(0)]) as run,
            mock.patch.object(rc.time, "sleep") as sleep,
            redirect_stdout(io.StringIO()),
        ):
            rc.post_status("khmoiz/x", SHA, "success", "d")
        self.assertEqual(run.call_count, 2)
        sleep.assert_called_once_with(3)

    def test_stops_on_403(self):
        with (
            mock.patch.object(
                rc.subprocess, "run", return_value=done(1, "", "gh: Must have admin rights (HTTP 403)")
            ) as run,
            mock.patch.object(rc.time, "sleep") as sleep,
            redirect_stdout(io.StringIO()),
        ):
            with self.assertRaisesRegex(rc.HookError, "403"):
                rc.post_status("khmoiz/x", SHA, "success", "d")
        self.assertEqual(run.call_count, 1)
        sleep.assert_not_called()

    def test_gives_up_after_ten(self):
        with (
            mock.patch.object(rc.subprocess, "run", return_value=done(1, "", NO_COMMIT)) as run,
            mock.patch.object(rc.time, "sleep") as sleep,
            redirect_stdout(io.StringIO()),
        ):
            with self.assertRaisesRegex(rc.HookError, "gave up after 10"):
                rc.post_status("khmoiz/x", SHA, "success", "d")
        self.assertEqual(run.call_count, 10)
        self.assertEqual(sleep.call_count, 9)

    def test_missing_gh_fails(self):
        with mock.patch.object(rc.subprocess, "run", side_effect=FileNotFoundError("gh")):
            with self.assertRaisesRegex(rc.HookError, "gh cannot run"):
                rc.post_status("khmoiz/x", SHA, "success", "d")

    def test_remote_repo_from_url(self):
        for url in ("git@github.com:khmoiz/software-factory.git", "https://github.com/khmoiz/software-factory"):
            with mock.patch.object(rc, "git", return_value=url + "\n"):
                self.assertEqual(rc.remote_repo("origin"), "khmoiz/software-factory")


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
    def test_non_string_stage_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.toml"
            path.write_text('[[checks]]\nname = "a"\nrun = ["x"]\npaths = ["*"]\nstage = 1\n')
            with self.assertRaisesRegex(rc.HookError, "stage must be a string"):
                rc.load_checks(path)

    def test_git_hook_stage_this_runner_lacks_is_skipped_with_one_stderr_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.toml"
            path.write_text('[[checks]]\nname = "a"\nrun = ["x"]\npaths = ["*"]\nstage = "commit-msg"\n')
            err = io.StringIO()
            with redirect_stderr(err):
                self.assertEqual(rc.load_checks(path), [])
            self.assertEqual(err.getvalue(), "skip a: stage commit-msg is newer than this runner\n")

    def test_stage_typo_fails_loudly(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.toml"
            path.write_text('[[checks]]\nname = "a"\nrun = ["x"]\npaths = ["*"]\nstage = "pre-psuh"\n')
            with self.assertRaisesRegex(rc.HookError, "pre-psuh is not a git hook name"):
                rc.load_checks(path)

    def test_skipped_stage_still_validates_min_level(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.toml"
            path.write_text(
                '[[checks]]\nname = "a"\nrun = ["x"]\npaths = ["*"]\nstage = "commit-msg"\nmin_level = "S9"\n'
            )
            with self.assertRaisesRegex(rc.HookError, "min_level"):
                rc.load_checks(path)

    def test_known_and_unknown_stage_runs_known_and_exits_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, ".github").mkdir()
            Path(tmp, ".github", "local-checks.toml").write_text(
                '[[checks]]\nname = "known"\nrun = ["true"]\npaths = ["*"]\nstage = "pre-commit"\n\n'
                '[[checks]]\nname = "future"\nrun = ["true"]\npaths = ["*"]\nstage = "commit-msg"\n'
            )
            Path(tmp, "a.txt").write_text("x\n")
            subprocess.run(["git", "init", "-q", tmp], check=True)
            subprocess.run(["git", "-C", tmp, "add", "a.txt"], check=True)
            cwd = os.getcwd()
            os.chdir(tmp)
            out, err = io.StringIO(), io.StringIO()
            try:
                with redirect_stdout(out), redirect_stderr(err):
                    code = rc.main(["pre-commit"])
            finally:
                os.chdir(cwd)
            self.assertEqual(code, 0)
            self.assertIn("PASS known", out.getvalue())
            self.assertNotIn("future", out.getvalue())
            self.assertEqual(err.getvalue(), "skip future: stage commit-msg is newer than this runner\n")

    def test_shell_string_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.toml"
            path.write_text('[[checks]]\nname = "a"\nrun = "cargo fmt"\npaths = ["*"]\nstage = "pre-push"\n')
            with self.assertRaisesRegex(rc.HookError, "argv"):
                rc.load_checks(path)


class MinLevelTest(unittest.TestCase):
    def test_min_level_runs_without_a_path_match(self):
        checks = [
            {"name": "test", "run": ["true"], "paths": ["*.rs"], "stage": "pre-push", "min_level": "S1"},
            {"name": "render", "run": ["true"], "paths": ["*.rs"], "stage": "pre-push", "min_level": "S2"},
        ]

        def names(level):
            return [c["name"] for c in rc.select(checks, "pre-push", ["README.md"], level)]

        self.assertEqual(names("S0"), [])
        self.assertEqual(names("S1"), ["test"])
        self.assertEqual(names("S2"), ["test", "render"])


class TriagePathTest(unittest.TestCase):
    def test_default_triage_is_the_factory_copy(self):
        self.assertTrue(os.path.isfile(rc.TRIAGE), rc.TRIAGE)


class FileListTest(unittest.TestCase):
    def test_files_token_expands_to_existing_files_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            here = os.path.join(tmp, "a.md")
            Path(here).write_text("x")
            out = rc.expand_argv(["tool", "{files}"], [here, os.path.join(tmp, "gone.md")])
        self.assertEqual(out, ["tool", here])

    def test_factory_token_is_the_checkout_root(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(rc.SELF))))
        self.assertEqual(rc.expand_argv(["python3", "{factory}"], []), ["python3", root])

    def test_no_existing_files_skips_without_running(self):
        runner = mock.Mock()
        check = {"name": "md", "run": ["tool", "{files}"], "paths": ["*.md"], "stage": "pre-commit"}
        ok, _, detail = rc.run_check(check, runner, files=["gone.md"])
        self.assertTrue(ok)
        self.assertEqual(detail, "no files to check")
        runner.assert_not_called()

    def test_dash_name_is_not_read_as_an_option(self):
        ste = {
            "name": "ste",
            "run": ["python3", "{factory}/baseline/hooks/ste-lint.py", "{files}"],
            "paths": ["*.md"],
            "stage": "pre-commit",
        }
        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                Path("-draft.md").write_text("The tool is set up. It runs.\n")
                self.assertEqual(rc.expand_argv(["tool", "{files}"], ["-draft.md"]), ["tool", "./-draft.md"])
                self.assertTrue(rc.run_check(ste, files=["-draft.md"])[0])
            finally:
                os.chdir(cwd)

    def test_ste_lint_example_fails_hard_findings_only(self):
        check = {
            "name": "ste",
            "run": ["python3", "{factory}/baseline/hooks/ste-lint.py", "{files}"],
            "paths": ["*.md"],
            "stage": "pre-commit",
        }
        with tempfile.TemporaryDirectory() as tmp:
            clean, bad = os.path.join(tmp, "clean.md"), os.path.join(tmp, "bad.md")
            Path(clean).write_text("The tool is set up. It runs.\n")
            Path(bad).write_text("The tool is set up; it runs.\n")
            self.assertTrue(rc.run_check(check, files=[clean])[0])
            self.assertFalse(rc.run_check(check, files=[bad])[0])

    def test_main_passes_only_matching_files_to_the_check(self):
        seen = []
        checks = [{"name": "md", "run": ["tool", "{files}"], "paths": ["*.md"], "stage": "pre-commit"}]
        with (
            mock.patch.object(rc, "git", side_effect=["/repo\n", "a.md\0b.py\0"]),
            mock.patch.object(rc.os, "chdir"),
            mock.patch.object(rc.os.path, "isfile", return_value=True),
            mock.patch.object(rc, "load_checks", return_value=checks),
            mock.patch.object(
                rc, "run_check", side_effect=lambda c, files=(): seen.append(list(files)) or (True, 0.0, "")
            ),
            mock.patch("sys.stdout", new=io.StringIO()),
        ):
            rc.main(["pre-commit"])
        self.assertEqual(seen, [["a.md"]])


class CheckEnvTest(unittest.TestCase):
    def test_git_vars_do_not_reach_checks(self):
        with mock.patch.dict(os.environ, {"GIT_DIR": "/x/.git", "GIT_INDEX_FILE": "/x/i", "PATH": "/bin"}):
            env = rc.check_env()
        self.assertNotIn("GIT_DIR", env)
        self.assertNotIn("GIT_INDEX_FILE", env)
        self.assertEqual(env["PATH"], "/bin")

    def test_foreign_pythonpath_does_not_reach_a_check(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"PYTHONPATH": d}):
            ok, _, detail = rc.run_check(
                {"run": [sys.executable, "-c", "import os, sys; sys.exit('PYTHONPATH' in os.environ)"]}
            )
        self.assertTrue(ok, detail)


class StubWarningTests(unittest.TestCase):
    def warn(self, stub_sha, pin):
        with tempfile.TemporaryDirectory() as d:
            cwd = os.getcwd()
            os.chdir(d)
            try:
                Path(rc.CONFIG).parent.mkdir(parents=True, exist_ok=True)
                Path(rc.CONFIG).write_text(f'factory_ref = "{pin}"\n')
                hook = Path(d, "pre-push")
                hook.write_text(f"#!/bin/sh\n# factory ref x = sha {stub_sha}\n")
                with mock.patch.object(rc, "git", return_value=str(hook) + "\n"):
                    return rc.stub_warning("pre-push")
            finally:
                os.chdir(cwd)

    def test_stale_stub_warns_with_fix(self):
        msg = self.warn("d" * 40, "5" * 40)
        self.assertIsNotNone(msg)
        assert msg is not None
        self.assertIn("pins factory dddddddddddd", msg)
        self.assertIn("install.py --repo", msg)

    def test_matching_stub_is_silent(self):
        self.assertIsNone(self.warn("5" * 40, "5" * 40))


class RefreshTests(unittest.TestCase):
    """Post stages: file ranges, the job argv (absolute path, neutral cwd), skips, and never failing git."""

    def fake_git(self, *args):
        if args[0] == "rev-parse":
            return "/repo\n" if "--show-toplevel" in args else "/repo/.git\n"
        return "a.py\n"

    def run_refresh(self, stage, extra=(), which="/usr/bin/graphify", ok=True):
        calls, seen = [], []

        def fake_chdir(path):
            calls.append(("chdir", path))

        def fake_run_check(check, files=()):
            calls.append(("run", check["run"]))
            seen.append(list(files))
            return ok, 0.0, "boom"

        checks = [{"name": "graph", "run": ["graphify", "update", "{repo}"], "paths": ["*.py"], "stage": stage}]
        with (
            mock.patch.object(rc, "git", side_effect=self.fake_git),
            mock.patch.object(rc.os, "getcwd", return_value="/repo"),
            mock.patch.object(rc.os, "chdir", side_effect=fake_chdir),
            mock.patch.object(rc.os.path, "isfile", return_value=True),
            mock.patch.object(rc, "load_checks", return_value=checks),
            mock.patch.object(rc.shutil, "which", return_value=which),
            mock.patch.object(rc, "run_check", side_effect=fake_run_check),
            redirect_stdout(io.StringIO()) as out,
        ):
            code = rc.refresh_main([stage, *extra])
        return code, calls, seen, out.getvalue()

    def test_job_gets_absolute_path_and_runs_from_git_dir(self):
        code, calls, seen, _ = self.run_refresh("post-commit")
        self.assertEqual(code, 0)
        self.assertEqual(calls[-2], ("chdir", "/repo/.git"))  # cwd is neutral right before the job
        self.assertEqual(calls[-1], ("run", ["graphify", "update", "/repo"]))  # the path, never "."
        self.assertEqual(seen, [["a.py"]])

    def test_missing_tool_skips_with_one_line(self):
        code, calls, _, out = self.run_refresh("post-commit", which=None)
        self.assertEqual(code, 0)
        self.assertNotIn("run", [c[0] for c in calls])
        self.assertIn("graphify not on PATH", out)

    def test_failing_job_does_not_fail_git(self):
        code, _, _, out = self.run_refresh("post-merge", ok=False)
        self.assertEqual(code, 0)
        self.assertIn("FAIL graph", out)

    def test_post_checkout_file_checkout_does_nothing(self):
        code, calls, _, out = self.run_refresh("post-checkout", extra=("old", "new", "0"))
        self.assertEqual(code, 0)
        self.assertNotIn("run", [c[0] for c in calls])
        self.assertIn("file checkout", out)

    def test_file_range_per_stage(self):
        with mock.patch.object(rc, "git", return_value="x.py\n") as git:
            rc.refresh_files("post-commit", [], "")
            self.assertEqual(git.call_args.args[0], "diff-tree")
            rc.refresh_files("post-merge", [], "")
            self.assertEqual(git.call_args.args[-2:], ("ORIG_HEAD", "HEAD"))
            rc.refresh_files("post-checkout", ["o", "n", "1"], "")
            self.assertEqual(git.call_args.args[-2:], ("o", "n"))
            self.assertIsNone(rc.refresh_files("post-checkout", ["o", "n", "0"], ""))
            rc.refresh_files("post-checkout", ["0" * 40, "n", "1"], "")  # new worktree: no old commit
            self.assertEqual(git.call_args.args, ("ls-tree", "-r", "--name-only", "n"))
            rc.refresh_files("post-rewrite", [], "a1 b1\nc2 d2\n")
            self.assertEqual(git.call_args_list[-1].args[-2:], ("c2", "d2"))

    def test_spawn_is_detached_and_returns_at_once(self):
        with (
            mock.patch.object(rc, "git", side_effect=self.fake_git),
            mock.patch.object(rc.subprocess, "Popen") as popen,
            mock.patch("builtins.open", mock.mock_open()),
            mock.patch.object(rc, "run_check") as run,
        ):
            code = rc.main(["post-checkout", "o", "n", "1"])
        self.assertEqual(code, 0)
        self.assertEqual(popen.call_args.args[0], [sys.executable, rc.SELF, "refresh", "post-checkout", "o", "n", "1"])
        self.assertTrue(popen.call_args.kwargs["start_new_session"])
        run.assert_not_called()


LABEL = {
    "name": "graphify-label-release",
    "run": ["graphify", "label", "{repo}", "--missing-only"],
    "paths": ["**"],
    "stage": "pre-push",
    "refs": ["refs/tags/v*"],
}


class RefJobTests(unittest.TestCase):
    """pre-push ref jobs: a `refs` glob picks the job; it runs detached and never blocks or counts toward the push."""

    def push(self, ref, label_error=None):
        def spawn(argv, **kw):
            if argv[:2] == ["graphify", "label"] and label_error:
                raise label_error
            return mock.Mock()

        popen = mock.Mock(side_effect=spawn)
        with (
            mock.patch.object(rc, "git", side_effect=fake_git),
            mock.patch.object(rc.os, "chdir"),
            mock.patch.object(rc.os.path, "isfile", side_effect=lambda p: p == rc.CONFIG),
            mock.patch.object(rc, "load_checks", return_value=[*CHECKS, LABEL]),
            mock.patch.object(rc, "gh_ready", return_value=None),
            mock.patch.object(rc, "run_check", return_value=(True, 0.0, "")) as run,
            mock.patch.object(rc.shutil, "which", return_value="/usr/bin/graphify"),
            mock.patch.object(rc.subprocess, "Popen", popen),
            mock.patch.object(rc.subprocess, "run"),
            mock.patch("builtins.open", mock.mock_open()),
            mock.patch("sys.stdin", io.StringIO(f"{ref} {SHA} {ref} {'0' * 40}\n")),
            redirect_stdout(io.StringIO()) as out,
        ):
            code = rc.main(["pre-push", "origin"])
        label_calls = [c for c in popen.call_args_list if c.args[0][:2] == ["graphify", "label"]]
        return code, label_calls, run, out.getvalue()

    def test_v_tag_push_starts_the_label_job_detached_from_git_dir(self):
        code, label_calls, run, out = self.push("refs/tags/v1.2.0")
        self.assertEqual(code, 0)
        self.assertEqual(len(label_calls), 1)
        self.assertEqual(label_calls[0].args[0], ["graphify", "label", "/repo", "--missing-only"])
        self.assertEqual(label_calls[0].kwargs["cwd"], "/repo/.git")
        self.assertTrue(label_calls[0].kwargs["start_new_session"])
        self.assertIn("refresh pre-push: graphify-label-release started", out)
        self.assertNotIn("graphify-label-release", [c.args[0]["name"] for c in run.call_args_list])

    def test_branch_push_does_not_start_the_label_job(self):
        code, label_calls, _, _ = self.push("refs/heads/feat/x")
        self.assertEqual(code, 0)
        self.assertEqual(label_calls, [])

    def test_a_failing_spawn_never_blocks_the_push(self):
        code, label_calls, _, out = self.push("refs/tags/v1.2.0", label_error=OSError("no fork"))
        self.assertIn("not started", out)
        self.assertEqual(code, 0)

    def test_ref_checks_are_not_selected_by_stage_or_level(self):
        self.assertEqual(rc.select([LABEL], "pre-push", ["a.py"], "S4"), [])
        self.assertEqual(rc.select([LABEL], "pre-push", ["a.py"], "S0"), [])

    def test_refs_needs_pre_push_stage(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.toml"
            path.write_text(
                '[[checks]]\nname = "a"\nrun = ["x"]\npaths = ["**"]\nstage = "post-commit"\nrefs = ["refs/tags/v*"]\n'
            )
            with self.assertRaisesRegex(rc.HookError, "refs needs"):
                rc.load_checks(path)


if __name__ == "__main__":
    unittest.main()


STE_LINT = Path(__file__).resolve().parent.parent / "ste-lint.py"


class SteSkipTests(unittest.TestCase):
    """Blockquotes, fenced code and ste:off regions are not linted; line numbers stay true."""

    def violation_lines(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "doc.md")
            Path(path).write_text(text, encoding="utf-8")
            proc = subprocess.run([sys.executable, str(STE_LINT), path, "--json"], capture_output=True, text=True)
        self.assertIn(proc.returncode, (0, 1), proc.stderr)
        return [v["line"] for v in json.loads(proc.stdout)["violations"]]

    def test_blockquote_is_skipped(self):
        self.assertEqual(self.violation_lines("> The tool is set up; it runs.\n\nBad; here.\n"), [3])

    def test_fenced_code_is_skipped(self):
        self.assertEqual(self.violation_lines("```\nx = 1; y = 2\n```\n\nBad; here.\n"), [5])

    def test_ste_off_region_is_skipped(self):
        text = "A; one.\n<!-- ste:off -->\nCopied; text.\n<!-- ste:on -->\nB; two.\n"
        self.assertEqual(self.violation_lines(text), [1, 5])
        self.assertEqual(self.violation_lines("<!-- ste:off -->\nCopied; text.\n<!-- ste:on -->\n"), [])

    def test_unclosed_ste_off_is_a_finding(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "doc.md")
            Path(path).write_text("Intro.\n  <!-- ste:off -->\nCopied; text.\n", encoding="utf-8")
            proc = subprocess.run([sys.executable, str(STE_LINT), path, "--json"], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 1, proc.stdout)
        found = [
            (v["line"], v["col"]) for v in json.loads(proc.stdout)["violations"] if v["rule"] == "unclosed-ste-off"
        ]
        self.assertEqual(found, [(2, 3)])
