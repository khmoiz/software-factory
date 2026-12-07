"""Tests for the --no-map guard in fill_briefs.py. Run: python3 -m unittest discover agent-review-gate/scripts/tests"""

import glob
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..")
FILL_BRIEFS = os.path.join(SCRIPTS, "fill_briefs.py")

_spec = importlib.util.spec_from_file_location("fill_briefs", FILL_BRIEFS)
fill_briefs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fill_briefs)


def run(*args, env=None):
    return subprocess.run([sys.executable, *args], capture_output=True, text=True, env=env)


from sandbox import SandboxTestCase  # noqa: E402


class CodeFilesTest(SandboxTestCase):
    def test_source_and_script_files_are_code(self):
        paths = ["src/ui.rs", "scripts/x.py", "run.sh", "web/app.ts", "web/app.tsx", "web/a.js", "cmd/main.go"]
        self.assertEqual(fill_briefs.code_files(paths), paths)

    def test_code_is_decided_by_extension_in_any_directory(self):
        paths = [".github/scripts/gate.py", "docs/build.sh", "skills/loop-work/scripts/x.mjs"]
        self.assertEqual(fill_briefs.code_files(paths), paths)

    def test_more_script_and_jsx_extensions_are_code(self):
        paths = ["a.cjs", "b.jsx", "c.bash"]
        self.assertEqual(fill_briefs.code_files(paths), paths)

    def test_docs_workflows_and_manifests_are_not_code(self):
        paths = [".github/workflows/ci.yml", "docs/x.md", "CHANGELOG.md", "Cargo.toml", "Cargo.lock"]
        self.assertEqual(fill_briefs.code_files(paths), [])

    def test_mixed_list_keeps_only_code(self):
        paths = ["CHANGELOG.md", "Cargo.toml", "agent-review-gate/scripts/fill_briefs.py"]
        self.assertEqual(fill_briefs.code_files(paths), ["agent-review-gate/scripts/fill_briefs.py"])


class NoMapGuardTest(SandboxTestCase):
    def setUp(self):
        super().setUp()
        self.home = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.home, ".hermes", "cache", "scratch"))
        self.bin = os.path.join(self.home, "bin")
        os.makedirs(self.bin)
        self.env = self.sandbox_env(HOME=self.home, PATH=self.bin + os.pathsep + os.environ["PATH"])
        self.map_file = os.path.join(self.home, "map.md")
        with open(self.map_file, "w") as f:
            f.write("MAP-MARKER src/a.py:1 target()\n")

    def tearDown(self):
        shutil.rmtree(self.home)

    def stub_gh(self, body):
        p = os.path.join(self.bin, "gh")
        with open(p, "w") as f:
            f.write(f"#!/bin/sh\n{body}\n")
        os.chmod(p, 0o755)

    def stub_gh_files(self, names):
        listing = os.path.join(self.home, "files.txt")
        with open(listing, "w") as f:
            f.write("\n".join(names) + "\n")
        self.stub_gh(f"cat {listing}")

    def brief_args(self, *extra):
        return (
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
            *extra,
        )

    def brief_text(self):
        with open(os.path.join(self.home, ".hermes", "cache", "scratch", "rb-k-1.md")) as f:
            return f.read()

    def test_no_map_on_code_pr_is_refused(self):
        self.stub_gh_files(["docs/x.md", "agent-review-gate/scripts/fill_briefs.py"])
        r = run(FILL_BRIEFS, *self.brief_args("--no-map", "docs only"), env=self.env)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("--no-map refused", r.stderr)
        self.assertIn("agent-review-gate/scripts/fill_briefs.py", r.stderr)
        self.assertIn("brief_map.py", r.stderr)
        self.assertIn("--map-file", r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.home, ".hermes", "cache", "scratch", "rb-k-1.md")))

    def test_refusal_names_at_most_five_files(self):
        self.stub_gh_files([f"src/f{i}.rs" for i in range(7)])
        r = run(FILL_BRIEFS, *self.brief_args("--no-map", "x"), env=self.env)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("src/f4.rs", r.stderr)
        self.assertNotIn("src/f5.rs", r.stderr)

    def test_no_map_on_docs_only_pr_passes(self):
        self.stub_gh_files(["CHANGELOG.md", "Cargo.toml", ".github/settings.yml"])
        r = run(FILL_BRIEFS, *self.brief_args("--no-map", "version bump only"), env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("No code map: version bump only", self.brief_text())

    def test_no_map_fails_closed_when_gh_fails(self):
        self.stub_gh("echo 'gh: not logged in' >&2; exit 1")
        r = run(FILL_BRIEFS, *self.brief_args("--no-map", "docs only"), env=self.env)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("gh failed: gh: not logged in", r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.home, ".hermes", "cache", "scratch", "rb-k-1.md")))

    def test_map_file_still_works_and_skips_gh(self):
        # gh fails if called, so a pass proves --map-file never runs the gh check.
        self.stub_gh("exit 1")
        r = run(FILL_BRIEFS, *self.brief_args("--map-file", self.map_file), env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("MAP-MARKER", self.brief_text())


class SandboxEscapeTest(SandboxTestCase):
    """Security probe: a real main() run writes only under the sandbox home."""

    def test_main_writes_brief_under_sandbox_home(self):
        from unittest import mock

        out = os.path.join(os.environ["HOME"], ".hermes", "cache", "scratch")
        os.makedirs(out)
        map_file = os.path.join(self.sandbox, "map.md")
        with open(map_file, "w") as f:
            f.write("MAP\n")
        argv = [
            "fill_briefs.py",
            "--repo",
            "o/r",
            "--pr",
            "7",
            "--issue",
            "8",
            "--round",
            "r1",
            "--role",
            "sec=Security=focus",
            "--map-file",
            map_file,
        ]
        with mock.patch.object(sys, "argv", argv):
            fill_briefs.main()
        written = [p for p in glob.glob(os.path.join(out, "rb-sec-7*.md"))]
        self.assertEqual(len(written), 1)
        self.assertTrue(written[0].startswith(self.sandbox))


if __name__ == "__main__":
    unittest.main()
