"""Tests for no_inline_scripts.py: block python -c and heredocs, allow script files.
Run: python3 -m unittest discover -s features/no-inline-scripts -p 'test_*.py'"""

import importlib.util
import json
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "agent-review-gate", "scripts", "tests"))

_spec = importlib.util.spec_from_file_location("no_inline_scripts", os.path.join(HERE, "no_inline_scripts.py"))
assert _spec is not None and _spec.loader is not None
guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(guard)

from sandbox import SandboxTestCase  # noqa: E402

SCRIPT = os.path.join(HERE, "no_inline_scripts.py")

BLOCKED = [
    "python3 -c 1",
    "python -c 'print(1)'",
    'python3.12 -c "import os"',
    "python3 -u -c 'print(1)'",
    'python3 -c"print(1)"',
    "cd x && python3 -c 'print(1)'",
    "python3 - <<'EOF'\nprint(1)\nEOF",
    "cat <<EOF\nhello\nEOF",
    "python3 <<EOF > out.txt",
]
ALLOWED = [
    "python3 file.py",
    "python3 ~/.hermes/cache/scratch/x.py",
    "python3 -m unittest discover",
    "cat <file",
    "git log --format='<%an>'",
    "echo hi",
]


class InlineScriptTests(SandboxTestCase):
    def test_blocked_forms(self):
        for cmd in BLOCKED:
            with self.subTest(cmd=cmd):
                self.assertTrue(guard.blocked({"tool_input": {"command": cmd}}))

    def test_allowed_forms(self):
        for cmd in ALLOWED:
            with self.subTest(cmd=cmd):
                self.assertFalse(guard.blocked({"tool_input": {"command": cmd}}))

    def test_hook_blocks_with_scratch_message(self):
        payload = json.dumps({"tool_input": {"command": "python3 -c 1"}})
        proc = subprocess.run([sys.executable, SCRIPT], input=payload, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("cache/scratch", json.loads(proc.stdout)["message"])

    def test_hook_allows_script_file(self):
        payload = json.dumps({"tool_input": {"command": "python3 file.py"}})
        proc = subprocess.run([sys.executable, SCRIPT], input=payload, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0)

    def test_hook_invalid_json_fails_closed(self):
        proc = subprocess.run([sys.executable, SCRIPT], input="{not json", capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main()
