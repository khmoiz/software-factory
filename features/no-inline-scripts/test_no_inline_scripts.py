"""Tests for no_inline_scripts.py: one table of command lines, each expected to block or pass.
Run: python3 -m unittest discover -s features/no-inline-scripts -p 'test_*.py'
NO_INLINE_HOOK=<path> runs the same table against another copy of the hook (e.g. an older head)."""

import importlib.util
import json
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "agent-review-gate", "scripts", "tests"))

SCRIPT = os.environ.get("NO_INLINE_HOOK") or os.path.join(HERE, "no_inline_scripts.py")
_spec = importlib.util.spec_from_file_location("no_inline_scripts", SCRIPT)
assert _spec is not None and _spec.loader is not None
guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(guard)

from sandbox import SandboxTestCase  # noqa: E402

B, P = True, False  # block, pass
TABLE = [
    # python -c, any spelling or position
    ("python3 -c 1", B),
    ("python -c 'print(1)'", B),
    ('python3.12 -c "import os"', B),
    ("python3 -u -c 'print(1)'", B),
    ('python3 -c"print(1)"', B),
    ("cd x && python3 -c 'print(1)'", B),
    ("/usr/bin/python3 -c 'print(1)'", B),
    ("/usr/bin/python3 -c 1", B),
    ("python3 -I -c 1", B),
    ("python3 -W ignore -c 'print(1)'", B),
    ("python3 -Sc 'print(1)'", B),
    ("python3 -Ic 'print(1)'", B),
    ("env python3 -c 1", B),
    ("env -i FOO=1 /opt/homebrew/bin/python3 -c 1", B),
    ("FOO=1 sudo nice -n 5 python3 -c 1", B),
    ("echo x | xargs python3 -c 1", B),
    # nested: sh -c, eval, backticks, $( )
    ("sh -c 'python3 -c 1'", B),
    ('bash -c "python3 -c 1"', B),
    ("zsh -c 'python3 -c 1'", B),
    ("bash -c 'ls\npython3 -c 1'", B),
    ("eval 'python3 -c 1'", B),
    ("`python3 -c 1`", B),
    ("echo `python3 -c 1`", B),
    ("$(python3 -c 1)", B),
    ('echo "$(python3 -c 1)"', B),
    # python reading code from stdin
    ("echo 'print(1)' | python3", B),
    ("printf 'print(1)' | python3 -u", B),
    ("cat x | python3 -", B),
    ("cat x | /usr/bin/python3", B),
    ("python3 - < x.py", B),
    ("python3 < x.py", B),
    ("python3 < code.py", B),
    ("python3 <<< 'print(1)'", B),
    ("echo 'x=1' | python3\nls", B),
    # heredocs, any command
    ("python3 - <<'EOF'\nprint(1)\nEOF", B),
    ("cat <<EOF\nhello\nEOF", B),
    ("cat <<-EOF\nhi\nEOF", B),
    ("python3 <<EOF > out.txt", B),
    ("bash <<EOF", B),
    # python as an argument, info calls, script files
    ("python3 file.py", P),
    ("python3 ~/.hermes/cache/scratch/x.py", P),
    ("python3 ~/.hermes/cache/scratch/x.py < in.txt", P),
    ("python3 file.py < input.txt", P),
    ("cat x | python3 file.py", P),
    ("python3 x.py 2>&1 | tail -5", P),
    ("python3 -m unittest discover", P),
    ("python3 -m unittest discover -s features/no-inline-scripts -p 'test_*.py'", P),
    ("python3 -m pytest -c x.ini", P),
    ("python3 --version", P),
    ("python3 -V", P),
    ("python3 -h", P),
    ("which python3", P),
    ("brew info python3", P),
    ("brew upgrade python3", P),
    ("grep -n python3 x", P),
    ("git log --grep python3", P),
    ("echo python3", P),
    ("type python3", P),
    ("command -v python3", P),
    ("ls /usr/bin/python3", P),
    ("pip3 show requests | grep python3", P),
    ("ls | grep python", P),
    ("gh pr list --search python3", P),
    ("grep -c x file", P),
    ("cat <file", P),
    ("cat <<< 'hi'", P),
    ("echo 'a << b'", P),
    ("git log --format='<%an>'", P),
    ("echo hi", P),
    # round 4 reviewer rows: python -c after any wrapper or shell keyword
    ("uv run python -c 'print(1)'", B),
    ("uv run python3 -c 1", B),
    ("timeout 10 python3 -c 1", B),
    ("timeout 60 python3 -c 1", B),
    ("/usr/bin/env -S python3 -c 1", B),
    ("env -S 'python3 -c 1'", B),
    ("nohup python3 -c 1", B),
    ("{ python3 -c 1; }", B),
    ("if true; then python3 -c 1; fi", B),
    ("for i in 1; do python3 -c 1; done", B),
    ("cd /tmp && PYTHONPATH=. python3 -Ic 'import x'", B),
    ('bash -lc "python3 -c 1"', B),
    ("echo 1 | python3", B),
    ("echo python3 -c", B),  # accepted false block: harmless, see README
    ("python3 -Wignore::DeprecationWarning run.py", P),
    ("python3 -m json.tool < data.json", P),
    ('git commit -m "avoid python3 -c and <<EOF"', B),  # accepted false block: quotes are not parsed for -c
    ('git commit -m "avoid python -m and <<EOF"', P),
    ("python3 tool.py --count -c 3", P),
    ("grep -c '<<' notes.md", P),
    ("python3 -X dev run.py", P),
    ("cat in.json | python3 run.py", P),
    ("gh pr view 120 --json title -q .title", P),
    # round 5: -c rule reads the raw line, so substitutions and quotes cannot hide it
    ("echo \"$(python3 -c 'import sys;print(sys.argv)')\"", B),
    ("x=$(python3 -c 'print(1)')", B),
    ("echo `python3 -c 'print((1))'`", B),
    ('echo "${x:-$(python3 -c 1)}"', B),
    ("pip install python-dateutil -c constraints.txt", P),
]


class InlineScriptTests(SandboxTestCase):
    def test_table(self):
        for cmd, want in TABLE:
            with self.subTest(cmd=cmd):
                self.assertEqual(guard.blocked({"tool_input": {"command": cmd}}), want)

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
