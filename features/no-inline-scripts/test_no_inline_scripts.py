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


def run_guard(cmd):
    return guard.blocked({"tool_input": {"command": cmd}})


class InlineScriptTests(SandboxTestCase):
    def test_blocks_absolute_path_python_c(self):
        self.assertTrue(run_guard("/usr/bin/python3 -c 'print(1)'"))

    def test_blocks_sh_c_wrapped_python(self):
        self.assertTrue(run_guard("sh -c 'python3 -c 1'"))

    def test_blocks_bash_c_wrapped_python(self):
        self.assertTrue(run_guard('bash -c "python3 -c 1"'))

    def test_blocks_zsh_c_wrapped_python(self):
        self.assertTrue(run_guard("zsh -c 'python3 -c 1'"))

    def test_blocks_env_wrapped_python_c(self):
        self.assertTrue(run_guard("env -i FOO=1 /opt/homebrew/bin/python3 -c 1"))

    def test_blocks_python_w_flag_before_c(self):
        self.assertTrue(run_guard("python3 -W ignore -c 'print(1)'"))

    def test_blocks_python_combined_Sc(self):
        self.assertTrue(run_guard("python3 -Sc 'print(1)'"))

    def test_blocks_python_combined_Ic(self):
        self.assertTrue(run_guard("python3 -Ic 'print(1)'"))

    def test_blocks_heredoc_dash(self):
        self.assertTrue(run_guard("cat <<-EOF\nhi\nEOF"))

    def test_allows_here_string(self):
        self.assertFalse(run_guard("cat <<< 'hi'"))

    def test_allows_lt_lt_inside_quotes(self):
        self.assertFalse(run_guard("echo 'a << b'"))

    def test_blocks_pipe_into_python_stdin(self):
        self.assertTrue(run_guard("echo 'print(1)' | python3"))

    def test_blocks_pipe_into_python_dash(self):
        self.assertTrue(run_guard("cat x | python3 -"))

    def test_blocks_python_stdin_from_file_redirect(self):
        self.assertTrue(run_guard("python3 - < x.py"))

    def test_blocks_python_no_arg_file_redirect(self):
        self.assertTrue(run_guard("python3 < x.py"))

    def test_blocks_python_here_string(self):
        self.assertTrue(run_guard("python3 <<< 'print(1)'"))

    def test_blocks_absolute_path_python_stdin(self):
        self.assertTrue(run_guard("cat x | /usr/bin/python3"))

    def test_blocks_python_stdin_after_newline(self):
        self.assertTrue(run_guard("echo 'x=1' | python3\nls"))

    def test_allows_script_file_with_redirect(self):
        self.assertFalse(run_guard("python3 file.py < input.txt"))

    def test_allows_pipe_into_script_file(self):
        self.assertFalse(run_guard("cat x | python3 file.py"))

    def test_allows_python_module_run(self):
        self.assertFalse(run_guard("python3 -m unittest discover -s features/no-inline-scripts -p 'test_*.py'"))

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
