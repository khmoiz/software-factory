"""Tests for merge_guard.py: one table of command lines, each expected to refuse (B) or pass (P).
Run: python3 -m unittest discover features/merge-guard
MERGE_GUARD_HOOK=<path> runs the same table against another copy of the hook (e.g. a broken one)."""

import importlib.util
import json
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "agent-review-gate", "scripts", "tests"))

if os.environ.get("MERGE_GUARD_HOOK"):
    SCRIPT = os.environ["MERGE_GUARD_HOOK"]
    _spec = importlib.util.spec_from_file_location("merge_guard", SCRIPT)
    assert _spec is not None and _spec.loader is not None
    guard = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(guard)
else:
    SCRIPT = os.path.join(HERE, "merge_guard.py")
    sys.path.insert(0, HERE)
    import merge_guard as guard

from sandbox import SandboxTestCase  # noqa: E402

B, P = True, False  # refuse, pass
TABLE = [
    # gh pr merge, in any position of the command
    ("gh pr merge 5 --squash", B),
    ("gh pr merge 5", B),
    ("gh -R o/r pr merge 5", B),
    ("timeout 30 gh pr merge 5", B),
    ("gh pr view 5", P),
    ("gh pr list --search merge", P),
    ("gh pr list -R o/r --search merge", P),
    ("gh pr --hostname github.com merge 5 --squash", B),
    ("gh pr --foo bar merge 5", B),
    ("gh pr create --title merge", P),
    ("gh pr comment 5 --body merge", P),
    ("gh pr checkout merge", P),
    ("gh pr view merge", P),
    ("gh pr checks 5", P),
    ("gh --hostname github.com pr merge 5", B),
    ("gh pr -R o/r merge 5", B),
    ("gh pr \\\nmerge 5", B),  # line continuation between the words
    ("git commit \\\n--no-verify -m x", B),  # line continuation before the flag
    ("git --git-dir .git push --no-verify", B),
    ("git push -u origin b", P),
    ("git log -n 5", P),
    ("git commit -m x -- path", P),
    ("git commit --amend -m x", P),
    ("git commit -a -m x", P),
    ('gh pr comment 5 --body "use gh pr merge later"', P),
    # gh api on a pulls/<n>/merge path
    ("gh api -X PUT repos/o/r/pulls/5/merge", B),
    ("gh api repos/o/r/pulls/5/merge", B),
    ("gh api repos/o/r/pulls/5", P),
    # git commit --no-verify, or a short flag cluster that holds n
    ("git commit -n -m x", B),
    ("git commit -nm x", B),
    ("git commit --no-verify -m x", B),
    ("git commit -m x -n", B),
    ('git commit -m "note about --no-verify"', P),
    ("git commit -m x", P),
    ('git commit -am "x"', P),
    # git push --no-verify, after global options too
    ("git push --no-verify", B),
    ("git -c x=y push --no-verify", B),
    ("git push origin feat/x", P),
    ("git status", P),
    ("git log --grep='pr merge'", P),
    # nested: sh -c, bash -lc, eval, env -S, $( ), backticks, separators
    ('sh -c "gh pr merge 5"', B),
    ("bash -lc 'git push --no-verify'", B),
    ("eval 'gh pr merge 5'", B),
    ("env -S 'gh pr merge 5'", B),
    ("echo ok && gh pr merge 5", B),
    ("cd x; git commit -nm y", B),
    ("echo ok\ngh pr merge 5", B),
    ('echo "$(gh pr merge 5)"', B),
    ("echo `gh pr merge 5`", B),
    ("echo ok", P),
    ('git commit -m "fix" ; echo done', P),
    # the merge scripts run the gate in their own process
    ("python3 x/merge_when_green.py o/r#5=t", P),
    ("python3 merge_pr.py 5", P),
    # unbalanced quotes do not parse: refuse
    ('echo "unterminated', B),
]


class MergeGuardTests(SandboxTestCase):
    def test_table(self):
        for cmd, want in TABLE:
            with self.subTest(cmd=cmd):
                self.assertEqual(guard.check({"tool_input": {"command": cmd}}) is not None, want)

    def test_hook_refuses_merge_with_script_path(self):
        payload = json.dumps({"tool_input": {"command": "gh pr merge 5"}})
        proc = subprocess.run([sys.executable, SCRIPT], input=payload, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("merge_pr.py", json.loads(proc.stdout)["message"])

    def test_hook_refuses_hook_skip_with_fix_message(self):
        payload = json.dumps({"tool_input": {"command": "git push --no-verify"}})
        proc = subprocess.run([sys.executable, SCRIPT], input=payload, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("Fix the cause of the failed hook", json.loads(proc.stdout)["message"])

    def test_hook_refuses_non_object_tool_input(self):
        payload = json.dumps({"tool_input": "gh pr merge 5"})
        proc = subprocess.run([sys.executable, SCRIPT], input=payload, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2)

    def test_hook_allows_plain_command(self):
        payload = json.dumps({"tool_input": {"command": "gh pr view 5"}})
        proc = subprocess.run([sys.executable, SCRIPT], input=payload, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0)

    def test_hook_invalid_json_fails_closed(self):
        proc = subprocess.run([sys.executable, SCRIPT], input="{not json", capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main()
