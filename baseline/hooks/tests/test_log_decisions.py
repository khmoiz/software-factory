import subprocess
import sys
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import log_decisions as ld  # noqa: E402

BODY = "feat: x\n\nDecision: hooks.refresh: run jobs in the background\nRationale: never block git\n"
SHA = "a" * 40


def done(code=0, stdout="", stderr=""):
    return subprocess.CompletedProcess([], code, stdout=stdout, stderr=stderr)


class ParseTests(unittest.TestCase):
    def test_full_trailer_set(self):
        got = ld.parse_decision(BODY + "Supersedes: hooks.old\n")
        self.assertEqual(
            got,
            {
                "domain": "hooks",
                "decision": "refresh: run jobs in the background",
                "rationale": "never block git",
                "supersedes": "hooks.old",
            },
        )

    def test_missing_rationale_is_logged_as_none_given(self):
        got = ld.parse_decision("Decision: hooks.refresh: x\n")
        self.assertEqual(got, {"domain": "hooks", "decision": "refresh: x", "rationale": "none given"})

    def test_bad_slug_is_skipped(self):
        self.assertIsNone(ld.parse_decision("Decision: nodot: x\nRationale: why\n"))
        self.assertIsNone(ld.parse_decision("Decision: hooks.: x\nRationale: why\n"))
        self.assertIsNone(ld.parse_decision("no trailers here\n"))


class MainTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.seen = Path(self.tmp.name) / "decisions-logged"

    def run_main(self, git_out, base_code=0):
        def fake_run(argv, **kw):
            if argv[0] == "git":
                return done(0, git_out)
            return done(base_code, "", "" if base_code == 0 else "base down")

        with (
            mock.patch.object(ld.shutil, "which", return_value="/usr/bin/base"),
            mock.patch.object(ld, "seen_path", return_value=str(self.seen)),
            mock.patch.object(ld.subprocess, "run", side_effect=fake_run) as run,
        ):
            with redirect_stdout(io.StringIO()):
                code = ld.main(["HEAD"])
        return code, run

    def test_base_argv_is_a_list_and_logs_once_per_sha(self):
        git_out = f"{SHA}\x1f{BODY}\x1e"
        code, run = self.run_main(git_out)
        self.assertEqual(code, 0)
        base_calls = [c for c in run.call_args_list if c.args[0][0] == "base"]
        self.assertEqual(len(base_calls), 1)
        self.assertEqual(base_calls[0].args[0][:4], ["base", "decision", "log", "--domain"])
        self.assertNotIn("shell", base_calls[0].kwargs)
        with redirect_stdout(io.StringIO()):
            self.run_main(git_out)  # second run: the sha is in the seen-list
        base_calls = [c for c in run.call_args_list if c.args[0][0] == "base"]
        self.assertEqual(len(base_calls), 1)
        self.assertEqual(self.seen.read_text().split(), [SHA])

    def test_base_argv_matches_existing_records(self):
        code, run = self.run_main(f"{SHA}\x1f{BODY}\x1e")
        argv = [c.args[0] for c in run.call_args_list if c.args[0][0] == "base"][0]
        self.assertEqual(
            argv,
            [
                "base",
                "decision",
                "log",
                "--domain",
                "hooks",
                "--decision",
                "refresh: run jobs in the background",
                "--rationale",
                "never block git",
            ],
        )

    def test_failed_base_is_not_recorded(self):
        with redirect_stdout(io.StringIO()):
            code, _ = self.run_main(f"{SHA}\x1f{BODY}\x1e", base_code=1)
        self.assertEqual(code, 0)
        self.assertFalse(self.seen.exists())

    def test_missing_base_skips_with_one_line(self):
        with (
            mock.patch.object(ld.shutil, "which", return_value=None),
            mock.patch.object(ld.subprocess, "run") as run,
            redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(ld.main(["HEAD"]), 0)
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
