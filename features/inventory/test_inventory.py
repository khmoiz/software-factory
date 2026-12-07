"""Tests for inventory.py: missing, manifest and drift on a fixture home."""

import io
import pathlib
import tempfile
import unittest
from contextlib import redirect_stdout

import inventory


def _skill(home, text="a"):
    p = home / ".hermes/skills/cat/foo"
    p.mkdir(parents=True)
    (p / "SKILL.md").write_text(text)


def _run(home, root):
    out = io.StringIO()
    with redirect_stdout(out):
        rc = inventory.main(home=home, root=root)
    return rc, out.getvalue()


class InventoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.home = self.tmp / "home"
        self.root = self.tmp / "repo"
        self.root.mkdir()
        (self.root / "features/inventory").mkdir(parents=True)
        _skill(self.home)

    def test_missing_skill_exits_1_and_names_it(self):
        rc, out = _run(self.home, self.root)
        self.assertEqual(rc, 1)
        self.assertIn("missing skill foo", out)

    def test_manifest_entry_exits_0(self):
        (self.root / "features/inventory/manifest.toml").write_text('[third_party]\nfoo = "hub: official/cat/foo"\n')
        rc, out = _run(self.home, self.root)
        self.assertEqual(rc, 0, out)

    def test_drifted_skill_reports_drift(self):
        (self.root / "skills/foo").mkdir(parents=True)
        (self.root / "skills/foo/SKILL.md").write_text("b")
        rc, out = _run(self.home, self.root)
        self.assertEqual(rc, 1)
        self.assertIn("drift skill foo", out)
        (self.root / "skills/foo/SKILL.md").write_text("a")
        rc, out = _run(self.home, self.root)
        self.assertEqual(rc, 0, out)


if __name__ == "__main__":
    unittest.main()
