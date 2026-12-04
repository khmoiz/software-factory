import json
import pathlib
import subprocess
import sys
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "no_recursive_delete.py"
sys.path.insert(0, str(SCRIPT.parent))
import no_recursive_delete as guard  # noqa: E402

BLOCKED = [
    "rm -rf build",
    "rm -fr build",
    "rm -r build",
    "rm -R build",
    "rm --recursive build",
    "cd x && rm -rf y",
    "ls | xargs rm -r",
    "find . -type d -name cache -delete",
    "sudo rm -rf /tmp/x",
]
ALLOWED = [
    "rm file.txt",
    "rm -f file.txt",
    "trash dir",
    "echo 'rm -rf build'",
    'echo "rm -rf build"',
    "grep -rn rm src",
    "find . -name '*.pyc' -delete",
    "git status",
    "cat rmlist.txt",
]


class RecursiveDeleteTests(unittest.TestCase):
    def test_blocked_forms(self):
        for cmd in BLOCKED:
            with self.subTest(cmd=cmd):
                self.assertTrue(guard.recursive_delete(cmd))

    def test_allowed_forms(self):
        for cmd in ALLOWED:
            with self.subTest(cmd=cmd):
                self.assertFalse(guard.recursive_delete(cmd))

    def test_code_payload_rmtree(self):
        self.assertTrue(guard.blocked({"tool_input": {"code": "shutil.rmtree('x')"}}))

    def test_hook_exit_code_and_message(self):
        payload = json.dumps({"tool_input": {"command": "rm -rf scratch"}})
        proc = subprocess.run([sys.executable, str(SCRIPT)], input=payload, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("trash", json.loads(proc.stdout)["message"])

    def test_hook_allows_plain_rm(self):
        payload = json.dumps({"tool_input": {"command": "rm file.txt"}})
        proc = subprocess.run([sys.executable, str(SCRIPT)], input=payload, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0)


if __name__ == "__main__":
    unittest.main()
