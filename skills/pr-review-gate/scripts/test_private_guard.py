import subprocess
import sys
import tempfile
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
        self.assertEqual(hits(d, [("user-name", "someone")]), ["scratch"])

    def test_same_name_elsewhere_not_skipped(self):
        self.assertTrue(hits(diff("docs/private_guard.py", "me@corp.io"), []))
        self.assertTrue(hits(diff("x/skills/pr-review-gate/scripts/test_private_guard.py", "me@corp.io"), []))
        self.assertEqual(hits(diff("skills/pr-review-gate/scripts/test_private_guard.py", "me@corp.io"), []), [])

    def test_plus_line_decides_path(self):
        g = "skills/pr-review-gate/scripts/private_guard.py"
        cases = [
            f"diff --git a/x b/{g} b/x b/{g}\n+++ b/x b/{g}",  # folder named "x b"
            f"diff --git a/old.py b/{g}\n+++ b/{g} ",  # rename, +++ line differs
            f'diff --git a/{g} b/{g}\n+++ "b/{g}"',  # quoted path
            f"diff --git a/{g} b/{g}\n+++ /dev/null",  # deletion
            f"diff --git a/x.md b/x.md\n+++ b/x.md\n@@ -0,0 +1,2 @@\n+++ b/{g}",  # +++ inside a hunk
        ]
        for head in cases:
            self.assertTrue(hits(head + "\n@@ -0,0 +1 @@\n+me@corp.io", []), head)
        self.assertEqual(hits(diff(g, "me@corp.io"), []), [])

    def test_form_feed_can_not_fake_own_header(self):
        # review of #158 round 3: added content with form feeds faked a diff --git and the guard +++ line
        d = diff(
            "docs/a.md",
            "x\fdiff --git a/skills/pr-review-gate/scripts/private_guard.py b/skills/pr-review-gate/scripts/private_guard.py",
            "y\f+++ b/skills/pr-review-gate/scripts/private_guard.py",
            "me@corp.io",
        )
        self.assertTrue(hits(d, []))

    def test_bare_cr_in_file_can_not_fake_own_header(self):
        # review of #158 check round: read_text() turned a bare CR into a newline before the split
        d = diff(
            "docs/a.md",
            "x\rdiff --git a/skills/pr-review-gate/scripts/private_guard.py b/skills/pr-review-gate/scripts/private_guard.py",
            "y\r+++ b/skills/pr-review-gate/scripts/private_guard.py",
            "me@corp.io",
        )
        with tempfile.NamedTemporaryFile("wb", suffix=".diff", delete=False) as f:
            f.write(d.encode())
        guard = str(Path(__file__).with_name("private_guard.py"))
        for args, data in (([f.name], None), (["-"], d.encode())):
            r = subprocess.run([sys.executable, guard, *args], input=data, capture_output=True)
            self.assertNotEqual(r.returncode, 0, args)
        Path(f.name).unlink()

    def test_home_path_in_other_file(self):
        d = (
            diff("skills/pr-review-gate/scripts/private_guard.py", "me@corp.io")
            + "\n"
            + diff("x.md", "/Users/realname/x")
        )
        self.assertEqual(hits(d, [("home-path", "/Users/realname")]), [("home-path", 8)])


if __name__ == "__main__":
    unittest.main()
