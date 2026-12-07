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


from sandbox import SandboxTestCase  # noqa: E402


class GhBodyLintTests(SandboxTestCase):
    def setUp(self):
        super().setUp()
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
            "gh issue list --search 'kick off'",
            f"gh pr review 1 --approve -F {self.good}",
            f"gh api repos/o/r/issues/1/comments -F body=@{self.good}",
            f"gh api repos/o/r/pulls/1/reviews --input {self.good}",
            "gh api repos/o/r/issues -f title='kick off'",
        ]:
            with self.subTest(cmd=cmd):
                r = run(cmd)
                self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_relative_path_uses_cwd_and_cd(self):
        sub = pathlib.Path(self.dir.name, "sub")
        sub.mkdir()
        cases = [
            ("gh pr comment 1 -F bad.md", self.dir.name),
            ("cd sub && cd .. && gh pr comment 1 -F bad.md", self.dir.name),
            (f"cd {self.dir.name}; gh pr comment 1 --body-file=bad.md", "/"),
            ("cd .. && gh pr comment 1 -F bad.md", str(sub)),
        ]
        for cmd, cwd in cases:
            with self.subTest(cmd=cmd):
                msg = hook.check({"cwd": cwd, "tool_input": {"command": cmd}})
                self.assertIn("bad.md:2 phrasal-verb", msg or "")
        self.assertEqual(hook.findings("cd ~ && gh pr comment 1 -F no-such-t58.md", self.dir.name),
                         ["no-such-t58.md:0 write-first"])  # fmt: skip
        self.assertEqual(hook.findings("cd sub && gh pr comment 1 -F ../good.md", self.dir.name), [])

    def test_pushd_and_popd_resolve_relative_body_paths(self):
        bad = hook.findings(f"pushd {self.dir.name} && gh pr comment 1 -F bad.md", "/")
        clean = hook.findings(f"pushd {self.dir.name} && gh pr comment 1 -F good.md", "/")
        self.assertIn("bad.md:2 phrasal-verb", bad)
        self.assertEqual(clean, [])

    def test_pushd_and_popd_restore_relative_body_path(self):
        blocked = hook.findings("pushd sub && popd && gh pr comment 1 -F bad.md", self.dir.name)
        allowed = hook.findings("pushd sub && popd && gh pr comment 1 -F good.md", self.dir.name)
        self.assertIn("bad.md:2 phrasal-verb", blocked)
        self.assertEqual(allowed, [])

    def test_single_letter_joined_equals_is_stripped(self):
        self.assertEqual(hook.findings(f"gh pr comment 1 -F={self.good}"), [])
        self.assertEqual(hook.findings("gh api x -fbody='The tool runs in 2 s.'"), [])

    def test_unmodeled_pushd_requires_absolute_body_path(self):
        for form in ["pushd", "pushd +1", "pushd -1"]:
            with self.subTest(form=form):
                self.assertEqual(
                    hook.findings(f"{form} && gh pr comment 1 -F good.md", self.dir.name),
                    ["good.md:0 use an absolute path"],
                )
                self.assertEqual(hook.findings(f"{form} && gh pr comment 1 -F {self.good}", self.dir.name), [])

    def test_folder_change_in_subshell_requires_absolute_body_path(self):
        # `pushd d & gh ...` and `(cd d; gh ...)` change the folder where the lint cannot follow
        for cmd in [
            "pushd d & gh pr comment 1 -F good.md",
            "cd d | gh pr comment 1 -F good.md",
            "(cd d; gh pr comment 1 -F good.md)",
            "cd `echo d` && gh pr comment 1 -F good.md",
        ]:
            with self.subTest(cmd=cmd):
                found = hook.findings(cmd, self.dir.name)
                self.assertEqual(len(found), 1)
                self.assertTrue(found[0].endswith(":0 use an absolute path"), found)
        self.assertEqual(hook.findings(f"(cd d) ; gh pr comment 1 -F {self.good}", self.dir.name), [])

    def test_gh_in_parentheses_and_cd_variable(self):
        self.assertNotEqual(hook.findings("(gh pr comment 1 -b 'We kick off the job.')", self.dir.name), [])
        self.assertEqual(hook.findings("(gh pr comment 1 -b 'Run the tests.')", self.dir.name), [])
        found = hook.findings('cd "$D" && gh pr comment 1 -F good.md', self.dir.name)
        self.assertEqual(found, ["good.md:0 use an absolute path"])

    def test_joined_short_flags_linted(self):
        blocked = [
            "gh api repos/o/r/issues/1/comments -fbody='we kick off'",
            "gh api repos/o/r/issues/1/comments -Fbody='we kick off'",
            "gh api repos/o/r/issues/1/comments -Fbody=@bad.md",
            "gh pr comment 1 -b'we kick off'",
        ]
        for cmd in blocked:
            with self.subTest(cmd=cmd):
                self.assertEqual(run(cmd).returncode, 2)
        allowed = [
            "gh api repos/o/r/issues/1/comments -fbody='The tool runs in 2 s.'",
            f"gh api repos/o/r/issues/1/comments -Fbody=@{self.good}",
            "gh pr comment 1 -b'The tool runs in 2 s.'",
        ]
        for cmd in allowed:
            with self.subTest(cmd=cmd):
                self.assertEqual(run(cmd).returncode, 0)

    def test_write_first_blocked(self):
        for cmd in [
            f"gh issue comment 1 --body-file {self.dir.name}/missing.md",
            "gh issue comment 1 -F -",
            "gh pr comment 1 --body-file -",
            f"echo hi > {self.good} && gh pr comment 1 -F {self.good}",
            f"echo hi >> {self.good}; gh pr comment 1 -F {self.good}",
            f"echo hi | tee {self.good} && gh pr comment 1 -F {self.good}",
            f"cd {self.dir.name} && echo hi > good.md && gh pr comment 1 -F good.md",
            "gh api repos/o/r/issues/1/comments -F body=@-",
            "gh api repos/o/r/issues/1/comments --input -",
        ]:
            with self.subTest(cmd=cmd):
                r = run(cmd)
                self.assertEqual(r.returncode, 2)
                self.assertTrue(json.loads(r.stdout)["message"].endswith(hook.WRITE_FIRST))

    def test_pr_review_and_api_bodies_linted(self):
        for cmd in [
            "gh pr review 1 --comment --body 'we kick off'",
            "gh pr review 1 -r -b 'we kick off'",
            f"gh pr review 1 --comment --body-file {self.bad}",
            f"gh pr review 1 --comment -F {self.bad}",
            "gh api repos/o/r/issues/1/comments -f body='we kick off'",
            "gh api repos/o/r/issues/1/comments --raw-field body='we kick off'",
            "gh api repos/o/r/issues/1/comments --field=body='we kick off'",
            f"gh api repos/o/r/issues/1/comments -F body=@{self.bad}",
            f"gh api repos/o/r/pulls/1/reviews --input {self.bad}",
        ]:
            with self.subTest(cmd=cmd):
                self.assertEqual(run(cmd).returncode, 2)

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
