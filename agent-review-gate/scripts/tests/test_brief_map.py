"""Tests for brief_map.py and the map gate in fill_briefs.py. Run: python3 -m unittest discover agent-review-gate/scripts/tests"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..")


def run(*args, cwd=None, env=None):
    return subprocess.run([sys.executable, *args], cwd=cwd, env=env, capture_output=True, text=True)


class BriefMapTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.d, "src"))
        with open(os.path.join(self.d, "src", "a.py"), "w") as f:
            f.write("def target():\n    pass\n\ndef caller():\n    target()\n")
        # Stub graphify and base on PATH: the test checks the map logic, not those tools.
        self.bin = os.path.join(self.d, "bin")
        os.makedirs(self.bin)
        for name, out in (("graphify", "NODE target() [src=src/a.py loc=L1]"), ("base", "No callers found.")):
            p = os.path.join(self.bin, name)
            with open(p, "w") as f:
                f.write(f"#!/bin/sh\necho '{out}'\n")
            os.chmod(p, 0o755)
        self.env = dict(os.environ, PATH=self.bin + os.pathsep + os.environ["PATH"])
        self.out = os.path.join(self.d, "map.md")

    def tearDown(self):
        shutil.rmtree(self.d)

    def test_map_has_graphify_nodes_and_the_grep_cross_check(self):
        r = run(
            os.path.join(SCRIPTS, "brief_map.py"),
            "--repo-dir",
            self.d,
            "--sym",
            "target",
            "--out",
            self.out,
            env=self.env,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        text = open(self.out).read()
        self.assertIn("NODE target() [src=src/a.py loc=L1]", text)
        # base found no callers; grep still finds the real call site.
        self.assertIn("src/a.py:5:", text)
        self.assertIn("did this map save you searching", text)

    def test_empty_map_fails_so_no_brief_ships_without_one(self):
        for name in ("graphify", "base"):
            with open(os.path.join(self.bin, name), "w") as f:
                f.write("#!/bin/sh\necho 'No callers found.'\n")
        r = run(
            os.path.join(SCRIPTS, "brief_map.py"),
            "--repo-dir",
            self.d,
            "--sym",
            "nothing_here",
            "--out",
            self.out,
            env=self.env,
        )
        self.assertEqual(r.returncode, 1)
        self.assertIn("every source came back empty", r.stderr)


class FillBriefsGateTest(unittest.TestCase):
    def test_refuses_without_a_map(self):
        r = run(
            os.path.join(SCRIPTS, "fill_briefs.py"),
            "--repo",
            "o/r",
            "--pr",
            "1",
            "--issue",
            "2",
            "--round",
            "x",
            "--role",
            "k=K=f",
        )
        self.assertEqual(r.returncode, 2)
        self.assertIn("run brief_map.py first", r.stderr)

    def test_no_map_reason_is_written_into_the_brief(self):
        home = tempfile.mkdtemp()
        os.makedirs(os.path.join(home, ".hermes", "cache", "scratch"))
        try:
            env = dict(os.environ, HOME=home)
            r = run(
                os.path.join(SCRIPTS, "fill_briefs.py"),
                "--repo",
                "o/r",
                "--pr",
                "1",
                "--issue",
                "2",
                "--round",
                "x",
                "--role",
                "k=K=f",
                "--no-map",
                "docs only",
                env=env,
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            text = open(os.path.join(home, ".hermes", "cache", "scratch", "rb-k-1.md")).read()
            self.assertIn("No code map: docs only", text)
        finally:
            shutil.rmtree(home)


if __name__ == "__main__":
    unittest.main()
