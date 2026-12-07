import json
import pathlib
import subprocess
import sys
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "no_recursive_delete.py"
sys.path.insert(0, str(SCRIPT.parent))
import no_recursive_delete as guard  # noqa: E402


from sandbox import SandboxTestCase  # noqa: E402


class RecursiveDeleteTests(SandboxTestCase):
    def test_blocked_forms(self):
        for cmd in guard.BLOCKED:
            with self.subTest(cmd=cmd):
                self.assertTrue(guard.recursive_delete(cmd))

    def test_allowed_forms(self):
        for cmd in guard.ALLOWED:
            with self.subTest(cmd=cmd):
                self.assertFalse(guard.recursive_delete(cmd))

    def test_code_payload_blocked(self):
        for code in guard.BLOCKED_CODE:
            with self.subTest(code=code):
                self.assertTrue(guard.blocked({"tool_input": {"code": code}}))

    def test_env_split_string_and_variable_rm_flags_blocked(self):
        for cmd in ['env -S "rm -rf x"', "env --split-string='rm -fr x'", "X=-rf; rm $X d", "rm $(echo -rf) d"]:
            with self.subTest(cmd=cmd):
                self.assertTrue(guard.recursive_delete(cmd))

    def test_code_payload_allowed(self):
        for code in guard.ALLOWED_CODE:
            with self.subTest(code=code):
                self.assertFalse(guard.blocked({"tool_input": {"code": code}}))

    def test_hook_exit_code_and_message(self):
        payload = json.dumps({"tool_input": {"command": "rm -rf scratch"}})
        proc = subprocess.run([sys.executable, str(SCRIPT)], input=payload, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("trash", json.loads(proc.stdout)["message"])

    def test_hook_allows_plain_rm(self):
        payload = json.dumps({"tool_input": {"command": "rm file.txt"}})
        proc = subprocess.run([sys.executable, str(SCRIPT)], input=payload, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0)

    def test_hook_invalid_json_fails_closed(self):
        proc = subprocess.run([sys.executable, str(SCRIPT)], input="{not json", capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("trash", json.loads(proc.stdout)["message"])

    def test_selftest_flag(self):
        proc = subprocess.run([sys.executable, str(SCRIPT), "--selftest"], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_quoted_data_of_non_shell_commands_allowed(self):
        for cmd in [
            'gh issue comment 1 --body "do not run rm -rf"',
            'git commit -m "note: rm -rf is blocked"',
            'gh issue comment 1 --body "use shutil.rmtree later"',
            'base decision log --rationale "os.removedirs cleans up"',
            "gh issue comment 1 --body \"os.system('rm -rf x')\"",
        ]:
            with self.subTest(cmd=cmd):
                self.assertFalse(guard.blocked({"tool_input": {"command": cmd}}))

    def test_shell_wrappers_and_code_still_blocked(self):
        for cmd in [
            'bash -c "rm -rf x"',
            "sh -c \"python3 -c 'import shutil; shutil.rmtree(1)'\"",
            "perl -e \"rmtree('x')\"",
            "python3 -c \"import os; os.removedirs('x')\"",
            "python3 - <<EOF\nimport shutil\nshutil.rmtree('x')\nEOF",
            "python3 - <<EOF\nsubprocess.run(['rm', '-rf', 'x'])\nEOF",
        ]:
            with self.subTest(cmd=cmd):
                self.assertTrue(guard.blocked({"tool_input": {"command": cmd}}))

    def test_review_round1_bypasses_blocked(self):
        for cmd in [
            'git -c alias.z="!rm -rf x" z',
            'git -c core.pager="rm -rf x" log',
            'gh alias set z "!rm -rf x"',
            'ssh h "rm -rf x"',
            'watch "rm -rf x"',
            'gh issue comment 1 --body "$(rm -rf x)"',
            'git commit -m "`rm -rf x`"',
            "python3 -c\"import shutil; shutil.rmtree('x')\"",
            "perl -e'rmtree(1)'",
            "node -e 'fs.removedirs(1)'",
        ]:
            with self.subTest(cmd=cmd):
                self.assertTrue(guard.blocked({"tool_input": {"command": cmd}}))

    def test_code_word_outside_code_allowed(self):
        for cmd in ["grep rmtree src/", "git log --grep removedirs", 'base task add -n "drop rm -rf"']:
            with self.subTest(cmd=cmd):
                self.assertFalse(guard.blocked({"tool_input": {"command": cmd}}))


if __name__ == "__main__":
    unittest.main()
