import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import argv_check as ac  # noqa: E402


class FindTests(unittest.TestCase):
    def check(self, source):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.py"
            path.write_text(source, encoding="utf-8")
            return ac.find(path)

    def test_membership_test_fails_with_file_and_line(self):
        got = self.check("import sys\nif '--test' in sys.argv:\n    pass\n")
        self.assertEqual(len(got), 1)
        self.assertTrue(got[0].endswith(":2 argv-membership: use argparse, so an unknown argument is refused"))
        self.assertIn("sample.py:2", got[0])

    def test_not_in_slice_fails(self):
        self.assertEqual(len(self.check("import sys\nif 'x' not in sys.argv[1:]:\n    pass\n")), 1)

    def test_argparse_passes(self):
        self.assertEqual(self.check("import argparse\np = argparse.ArgumentParser()\np.add_argument('--test')\n"), [])

    def test_same_text_in_string_or_comment_passes(self):
        src = "import sys\nMSG = \"'--test' in sys.argv\"\n# '--test' in sys.argv\n"
        self.assertEqual(self.check(src), [])

    def test_equality_on_whole_list_passes(self):
        self.assertEqual(self.check("import sys\nif sys.argv[1:] == ['--selftest']:\n    pass\n"), [])

    def test_unparsable_file_is_a_finding(self):
        got = self.check("def (:\n")
        self.assertEqual(len(got), 1)
        self.assertIn("does not parse", got[0])


if __name__ == "__main__":
    unittest.main()
