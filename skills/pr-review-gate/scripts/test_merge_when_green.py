import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from merge_when_green import guard_input  # noqa: E402

GUARD = Path(__file__).with_name("private_guard.py")
EMAIL = "write to me@corp.io"


def diff(path, *lines):
    return "\n".join([f"diff --git a/{path} b/{path}", f"--- a/{path}", f"+++ b/{path}", "@@ -1 +1 @@", *lines])


def guard_exit(text):
    return subprocess.run([sys.executable, str(GUARD), "-"], input=text, capture_output=True, text=True).returncode


class GuardFeedTest(unittest.TestCase):
    def test_added_email_blocked(self):
        self.assertEqual(guard_exit(guard_input(diff("docs/a.md", "+" + EMAIL))), 1)

    def test_own_fixture_email_allowed(self):
        d = diff("skills/pr-review-gate/scripts/test_private_guard.py", "+" + EMAIL)
        self.assertEqual(guard_exit(guard_input(d)), 0)

    def test_removed_email_allowed(self):
        self.assertEqual(guard_exit(guard_input(diff("docs/a.md", "-" + EMAIL))), 0)


if __name__ == "__main__":
    unittest.main()
