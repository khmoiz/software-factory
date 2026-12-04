import json
import pathlib
import subprocess
import sys
import tempfile
import time
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "gh_body_lint.py"
sys.path.insert(0, str(SCRIPT.parent))
import gh_body_lint as hook  # noqa: E402


def run(command, raw=None):
    data = raw if raw is not None else json.dumps({"tool_input": {"command": command}})
    return subprocess.run([sys.executable, str(SCRIPT)], input=data, capture_output=True, text=True)


class GhBodyLintTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.bad = pathlib.Path(self.dir.name, "bad.md")
        self.bad.write_text("Line one.\nWe kick off the run.\n")
        self.good = pathlib.Path(self.dir.name, "good.md")
        self.good.write_text("The tool runs in 2 s.\n")

    def test_hard_finding_in_body_file_blocked(self):
        r = run(f"gh issue create -t x --body-file {self.bad}")
        self.assertEqual(r.returncode, 2)
        msg = json.loads(r.stdout)["message"]
        self.assertIn(f"{self.bad}:2 phrasal-verb", msg)
        self.assertTrue(msg.endswith("Fix the text, then post again."))

    def test_local_path_in_body_blocked(self):
        for cmd in ["gh pr comment 3 --body 'log in /Users/me/x.txt'", "gh pr edit 3 --body=/home/me/a"]:
            with self.subTest(cmd=cmd):
                self.assertEqual(run(cmd).returncode, 2)

    def test_release_notes_file_blocked(self):
        self.assertEqual(run(f"git tag v1 && gh release create v1 --notes-file {self.bad}").returncode, 2)

    def test_allowed(self):
        for cmd in [
            f"gh pr create --title t -F {self.good}",
            "ls -la; git status",
            "echo 'we kick off' | grep kick",
            f"gh issue comment 1 --body-file {self.dir.name}/missing.md",
            "gh issue comment 1 -F -",
            "gh issue list --search 'kick off'",
        ]:
            with self.subTest(cmd=cmd):
                r = run(cmd)
                self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_message_capped(self):
        self.bad.write_text("".join(f"We kick off {i}.\n" for i in range(20)))
        msg = hook.check({"tool_input": {"command": f"gh pr create -F {self.bad}"}})
        self.assertEqual(len(msg.splitlines()), hook.MAX_LINES + 1)

    def test_bad_payload_fails_closed(self):
        self.assertEqual(run("", raw="not json").returncode, 2)

    def test_fast(self):
        t = time.perf_counter()
        run(f"gh pr create -F {self.bad}")
        self.assertLess(time.perf_counter() - t, 1.0)  # loose bound for slow CI; local target is 300 ms

    def test_selftest(self):
        r = subprocess.run([sys.executable, str(SCRIPT), "--selftest"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
