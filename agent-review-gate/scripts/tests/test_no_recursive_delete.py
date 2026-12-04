import json
import pathlib
import subprocess
import sys
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "no_recursive_delete.py"
sys.path.insert(0, str(SCRIPT.parent))
import no_recursive_delete as guard  # noqa: E402


class RecursiveDeleteTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
