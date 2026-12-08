import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from private_guard import hits  # noqa: E402


def diff(path, *added):
    return "\n".join([f"diff --git a/{path} b/{path}", f"+++ b/{path}", "@@ -0,0 +1 @@", *("+" + a for a in added)])


class GuardTest(unittest.TestCase):
    def test_decorator_not_email(self):
        self.assertEqual(hits(diff("t.py", '@pytest.mark.parametrize("x", [1])'), []), [])

    def test_plus_local_part_is_email(self):
        self.assertIn("email", [k for k, _ in hits(diff("a.md", "first+tag@gmail.com"), [])])

    def test_email_in_other_file(self):
        self.assertTrue(hits(diff("docs/a.md", "write to me@corp.io"), []))

    def test_own_fixtures_skipped(self):
        src = Path(__file__).with_name("private_guard.py").read_text()
        d = diff("skills/pr-review-gate/scripts/private_guard.py", *src.splitlines())
        self.assertEqual(hits(d, [("user-name", "someone")]), [])

    def test_same_name_elsewhere_not_skipped(self):
        self.assertTrue(hits(diff("docs/private_guard.py", "me@corp.io"), []))
        self.assertTrue(hits(diff("x/skills/pr-review-gate/scripts/test_private_guard.py", "me@corp.io"), []))
        self.assertEqual(hits(diff("skills/pr-review-gate/scripts/test_private_guard.py", "me@corp.io"), []), [])

    def test_home_path_in_other_file(self):
        d = (
            diff("skills/pr-review-gate/scripts/private_guard.py", "me@corp.io")
            + "\n"
            + diff("x.md", "/Users/realname/x")
        )
        self.assertEqual(hits(d, [("home-path", "/Users/realname")]), [("home-path", 8)])


if __name__ == "__main__":
    unittest.main()
