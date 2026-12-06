"""Tests for brief_map.py and the map gate in fill_briefs.py. Run: python3 -m unittest discover agent-review-gate/scripts/tests"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..")
BRIEF_MAP = os.path.join(SCRIPTS, "brief_map.py")


def run(*args, cwd=None, env=None):
    return subprocess.run([sys.executable, *args], cwd=cwd, env=env, capture_output=True, text=True)


class BriefMapTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.d, "src"))
        with open(os.path.join(self.d, "src", "a.py"), "w") as f:
            f.write('def target():\n    pass\n\ndef caller():\n    target("SECRET-TOKEN-123")\n')
        with open(os.path.join(self.d, "src", "b.py"), "w") as f:
            f.write("import a\n\ndef helper():\n    a.target()\n")
        # Stub graphify and base on PATH: the test checks the map logic, not those tools.
        self.bin = os.path.join(self.d, "bin")
        os.makedirs(self.bin)
        self.stub("graphify", "echo 'NODE target() [src=src/a.py loc=L1 community=x]'")
        self.stub("base", "printf 'src/a.py:1  target()\\n  called_by:\\n    src/b.py → helper()\\n'")
        self.env = dict(os.environ, PATH=self.bin + os.pathsep + os.environ["PATH"])
        self.out = os.path.join(self.d, "map.md")

    def tearDown(self):
        shutil.rmtree(self.d)

    def stub(self, name, body):
        p = os.path.join(self.bin, name)
        with open(p, "w") as f:
            f.write(f"#!/bin/sh\n{body}\n")
        os.chmod(p, 0o755)

    def read_map(self):
        with open(self.out) as f:
            return f.read()

    def brief_map(self, *syms):
        args = [BRIEF_MAP, "--repo-dir", self.d, "--out", self.out]
        for s in syms:
            args += ["--sym", s]
        return run(*args, env=self.env)

    def test_map_has_definitions_base_callers_and_grep_sites(self):
        r = self.brief_map("target")
        self.assertEqual(r.returncode, 0, r.stderr)
        text = self.read_map()
        self.assertIn("src/a.py:1 target()", text)
        self.assertIn("src/b.py:3 helper() calls it", text)
        # grep finds the call site base did not list.
        self.assertIn("src/a.py:5 target( call", text)
        self.assertIn("name the callers you checked", text)
        self.assertIn("did this map save you searching", text)

    def test_base_caller_without_a_definition_is_dropped(self):
        # Every entry must be file:line (#63). A caller base names but no file defines has no line.
        self.stub("base", "printf 'src/a.py:1  target()\\n  called_by:\\n    src/gone.py → ghost()\\n'")
        self.brief_map("target")
        with open(self.out) as f:
            text = f.read()
        self.assertNotIn("ghost", text)

    def test_map_never_copies_source_text(self):
        self.brief_map("target")
        self.assertNotIn("SECRET-TOKEN-123", self.read_map())

    def test_empty_map_fails_so_no_brief_ships_without_one(self):
        self.stub("graphify", "true")
        self.stub("base", "echo 'No callers found.'")
        r = self.brief_map("nothing_here")
        self.assertEqual(r.returncode, 1)
        self.assertIn("every source came back empty", r.stderr)

    def test_failed_or_missing_tools_count_as_empty(self):
        # A tool that prints an error and exits non-zero must not count as a found source.
        self.stub("graphify", "echo 'NODE fake() [src=x.py loc=L1]'; exit 1")
        os.remove(os.path.join(self.bin, "base"))
        env = dict(self.env, PATH=self.bin)  # no real base, no grep: every source fails
        r = run(BRIEF_MAP, "--repo-dir", self.d, "--sym", "target", "--out", self.out, env=env)
        self.assertEqual(r.returncode, 1, r.stdout)

    def test_map_is_capped_at_15_locations(self):
        nodes = "".join(f"NODE f{i}() [src=src/m{i}.py loc=L{i}]\\n" for i in range(5))
        callers = "".join(f"    src/c{i}.py → c{i}()\\n" for i in range(20))
        for i in range(20):
            with open(os.path.join(self.d, "src", f"c{i}.py"), "w") as f:
                f.write(f"def c{i}():\n    target()\n")
        self.stub("graphify", f"printf '{nodes}'")
        self.stub("base", f"printf 'src/a.py:1  target()\\n  called_by:\\n{callers}'")
        r = self.brief_map("target")
        self.assertEqual(r.returncode, 0, r.stderr)
        text = self.read_map()
        block = text.split("```")[1].strip().splitlines()
        self.assertEqual(len(block), 15)
        self.assertIn("more locations cut", text)


class FillBriefsGateTest(unittest.TestCase):
    def test_refuses_without_a_map(self):
        r = run(
            os.path.join(SCRIPTS, "fill_briefs.py"),
            *("--repo", "o/r", "--pr", "1", "--issue", "2", "--round", "x", "--role", "k=K=f"),
        )
        self.assertEqual(r.returncode, 2)
        self.assertIn("run brief_map.py first", r.stderr)

    def test_no_map_reason_is_written_into_the_brief(self):
        home = tempfile.mkdtemp()
        os.makedirs(os.path.join(home, ".hermes", "cache", "scratch"))
        # --no-map calls gh for the PR file list: stub it with a docs-only diff.
        stub_bin = os.path.join(home, "bin")
        os.makedirs(stub_bin)
        with open(os.path.join(stub_bin, "gh"), "w") as f:
            f.write("#!/bin/sh\necho CHANGELOG.md\n")
        os.chmod(os.path.join(stub_bin, "gh"), 0o755)
        try:
            env = dict(os.environ, HOME=home, PATH=stub_bin + os.pathsep + os.environ["PATH"])
            r = run(
                os.path.join(SCRIPTS, "fill_briefs.py"),
                *("--repo", "o/r", "--pr", "1", "--issue", "2", "--round", "x", "--role", "k=K=f"),
                *("--no-map", "docs only"),
                env=env,
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(os.path.join(home, ".hermes", "cache", "scratch", "rb-k-1.md")) as f:
                text = f.read()
            self.assertIn("No code map: docs only", text)
        finally:
            shutil.rmtree(home)


if __name__ == "__main__":
    unittest.main()
