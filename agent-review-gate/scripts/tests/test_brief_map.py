"""Tests for brief_map.py and the map gate and usage card in fill_briefs.py.

Run: python3 -m unittest discover agent-review-gate/scripts/tests
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..")
BRIEF_MAP = os.path.join(SCRIPTS, "brief_map.py")
FILL_BRIEFS = os.path.join(SCRIPTS, "fill_briefs.py")

# graphify stub: explain prints a definition and one caller; query prints one call edge.
# `touch` leaves a marker, so a test can see whether graphify ran at all.
GRAPHIFY_OK = """case "$1" in
  explain) touch "$MARK"; printf 'Node: target()\\n  Source:    src/a.py L1\\nConnections (1):\\n  <-- helper() [calls] [EXTRACTED] src/b.py:L3\\n'; exit 0;;
  query) printf 'EDGE helper() --calls [EXTRACTED context=call]--> target() at=src/b.py:L3\\n'; exit 0;;
esac"""


def run(*args, cwd=None, env=None):
    return subprocess.run([sys.executable, *args], cwd=cwd, env=env, capture_output=True, text=True)


def git_head(d):
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=d, capture_output=True, text=True).stdout.strip()


from sandbox import SandboxTestCase  # noqa: E402


class BriefMapTest(SandboxTestCase):
    def setUp(self):
        super().setUp()
        self.d = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.d, "src"))
        with open(os.path.join(self.d, "src", "a.py"), "w") as f:
            f.write('def target():\n    pass\n\ndef caller():\n    target("SECRET-TOKEN-123")\n')
        with open(os.path.join(self.d, "src", "b.py"), "w") as f:
            f.write("import a\n\ndef helper():\n    a.target()\n")
        subprocess.run(["git", "init", "-q"], cwd=self.d, check=True)
        subprocess.run(
            ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "init"],
            cwd=self.d,
            check=True,
        )
        self.mark = os.path.join(self.d, "graphify-called")
        self.write_graph(git_head(self.d))
        # Stub graphify and base on PATH: the test checks the map logic, not those tools.
        self.bin = os.path.join(self.d, "bin")
        os.makedirs(self.bin)
        self.stub("graphify", GRAPHIFY_OK)
        self.stub("base", "printf 'src/a.py:1  target()\\n  called_by:\\n    src/b.py → helper()\\n'")
        self.env = self.sandbox_env(PATH=self.bin + os.pathsep + os.environ["PATH"], MARK=self.mark)
        self.out = os.path.join(self.d, "map.md")

    def tearDown(self):
        shutil.rmtree(self.d)

    def stub(self, name, body):
        p = os.path.join(self.bin, name)
        with open(p, "w") as f:
            f.write(f"#!/bin/sh\n{body}\n")
        os.chmod(p, 0o755)

    def write_graph(self, built):
        os.makedirs(os.path.join(self.d, "graphify-out"), exist_ok=True)
        with open(os.path.join(self.d, "graphify-out", "graph.json"), "w") as f:
            json.dump({"built_at_commit": built, "nodes": [], "links": []}, f)

    def read_map(self):
        with open(self.out) as f:
            return f.read()

    def brief_map(self, *syms):
        args = [BRIEF_MAP, "--repo-dir", self.d, "--out", self.out]
        for s in syms:
            args += ["--sym", s]
        return run(*args, env=self.env)

    def test_map_has_definitions_graph_base_callers_and_grep_sites(self):
        r = self.brief_map("target")
        self.assertEqual(r.returncode, 0, r.stderr)
        text = self.read_map()
        self.assertIn("Graph: fresh", text)
        self.assertTrue(os.path.exists(self.mark), "graphify explain should run on a fresh graph")
        self.assertIn("src/a.py:1 target()", text)
        self.assertIn("src/b.py:3 helper() calls it", text)
        # grep finds the call site base did not list.
        self.assertIn("src/a.py:5 target( call", text)
        self.assertIn("name the callers you checked", text)
        self.assertIn("did this map save you searching", text)

    def test_start_here_block_has_trimmed_explain_and_next_commands(self):
        self.brief_map("src/a.py::target")
        text = self.read_map()
        self.assertIn("### Start here: `src/a.py::target`", text)
        self.assertIn("explain (trimmed): Node: target()", text)
        self.assertIn('graphify explain "src/a.py::target"', text)
        self.assertIn('graphify query "what calls target?" --context call', text)
        self.assertIn('grep -rn "target("', text)

    def test_exit_3_lists_the_ambiguous_paths(self):
        self.stub(
            "graphify",
            "printf \"Ambiguous: 'target' matches 2 nodes in different files.\\n  src/a.py\\n    id: a\\n"
            '  src/b.py\\n    id: b\\nRetry with path::symbol\\n"; exit 3',
        )
        r = self.brief_map("target")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("ambiguous `target`: retry with src/a.py::target, src/b.py::target", self.read_map())

    def test_exit_4_says_no_graph_match_and_keeps_grep(self):
        self.stub("graphify", "exit 4")
        r = self.brief_map("target")
        self.assertEqual(r.returncode, 0, r.stderr)
        text = self.read_map()
        self.assertIn("no graph match for `target`: use grep", text)
        self.assertIn("src/a.py:5 target( call", text)

    def test_generic_bare_name_is_refused_without_a_search(self):
        r = self.brief_map("main")
        self.assertEqual(r.returncode, 1)
        self.assertIn("give path::main", self.read_map())
        self.assertFalse(os.path.exists(self.mark), "a refused name must not reach graphify")

    def test_stale_graph_is_marked_and_graphify_does_not_run(self):
        self.write_graph("0" * 40)
        r = self.brief_map("target")
        self.assertEqual(r.returncode, 0, r.stderr)
        text = self.read_map()
        self.assertIn("stale graph: use grep (built at 0000000, HEAD is", text)
        self.assertIn("stale graph: use grep only", text)
        self.assertFalse(os.path.exists(self.mark), "a stale graph must not answer")
        self.assertIn("src/a.py:5 target( call", text)  # grep still runs

    def test_missing_graph_is_stale(self):
        os.remove(os.path.join(self.d, "graphify-out", "graph.json"))
        self.brief_map("target")
        self.assertIn("stale graph: use grep (no graphify-out/graph.json)", self.read_map())

    def test_base_caller_without_a_definition_is_dropped(self):
        # Every entry must be file:line (#63). A caller base names but no file defines has no line.
        self.stub("base", "printf 'src/a.py:1  target()\\n  called_by:\\n    src/gone.py → ghost()\\n'")
        self.brief_map("target")
        self.assertNotIn("ghost", self.read_map())

    def test_base_caller_whose_body_lacks_the_whole_name_is_dropped(self):
        # base matched `target_width` as a caller of `target`, but its body calls no `target(` identifier.
        with open(os.path.join(self.d, "src", "c.py"), "w") as f:
            f.write("def target_width():\n    return other_target_width()\n")
        self.stub("base", "printf 'src/a.py:1  target()\\n  called_by:\\n    src/c.py → target_width()\\n'")
        self.brief_map("target")
        self.assertNotIn("target_width", self.read_map())

    def test_calls_with_arguments_methods_and_paths_are_found(self):
        # grep -w missed `hms(5)`: a word character after `(` ends the match. These must all count.
        with open(os.path.join(self.d, "src", "t.py"), "w") as f:
            f.write(
                "def hms(secs):\n    return secs\n\ndef use():\n    hms(5)\n    x = obj.hms(1)\n    y = mod.hms(2)\n"
            )
        self.stub("graphify", "exit 4")
        self.stub("base", "exit 0")
        self.brief_map("hms")
        self.assertIn("src/t.py:5,6,7 hms( call", self.read_map())

    def test_false_identifier_match_is_not_a_call(self):
        # `cards_list_width(` contains `cards` but does not call it.
        with open(os.path.join(self.d, "src", "t.py"), "w") as f:
            f.write("def cards():\n    pass\n\ndef use():\n    cards_list_width(3)\n")
        self.stub("graphify", "exit 4")
        self.stub("base", "exit 0")
        self.brief_map("cards")
        text = self.read_map()
        self.assertNotIn("cards_list_width", text)
        self.assertNotIn("src/t.py", text)

    def test_caller_with_two_call_lines_is_one_entry(self):
        self.stub(
            "graphify",
            'case "$1" in explain) exit 4;; query) printf '
            "'EDGE helper() --calls [EXTRACTED context=call]--> target() at=src/b.py:L3\\n"
            "EDGE helper() --calls [EXTRACTED context=call]--> target() at=src/b.py:L4\\n'; exit 0;; esac",
        )
        self.brief_map("target")
        text = self.read_map()
        self.assertEqual(text.count("helper() calls it"), 1)
        self.assertIn("src/b.py:3,4 helper() calls it", text)

    def test_map_never_copies_source_text(self):
        self.brief_map("target")
        self.assertNotIn("SECRET-TOKEN-123", self.read_map())

    def test_empty_map_fails_so_no_brief_ships_without_one(self):
        self.stub("graphify", "exit 4")
        self.stub("base", "echo 'No callers found.'")
        r = self.brief_map("nothing_here")
        self.assertEqual(r.returncode, 1)
        self.assertIn("every source came back empty", r.stderr)

    def test_failed_or_missing_tools_count_as_empty(self):
        # A tool that prints an error and exits non-zero must not count as a found source.
        self.stub("graphify", "echo 'Node: fake()'; exit 1")
        os.remove(os.path.join(self.bin, "base"))
        env = dict(self.env, PATH=self.bin)  # no real base, no grep, no git: every source fails
        r = run(BRIEF_MAP, "--repo-dir", self.d, "--sym", "target", "--out", self.out, env=env)
        self.assertEqual(r.returncode, 1, r.stdout)

    def test_map_is_capped_at_15_locations(self):
        callers = "".join(f"  <-- c{i}() [calls] [EXTRACTED] src/c{i}.py:L2\\n" for i in range(20))
        for i in range(20):
            with open(os.path.join(self.d, "src", f"c{i}.py"), "w") as f:
                f.write(f"def c{i}():\n    target()\n")
        self.stub(
            "graphify",
            f"case \"$1\" in explain) printf 'Node: target()\\n  Source:    src/a.py L1\\nConnections (20):\\n{callers}'; exit 0;;"
            " query) exit 0;; esac",
        )
        r = self.brief_map("target")
        self.assertEqual(r.returncode, 0, r.stderr)
        text = self.read_map()
        block = text.split("```")[1].strip().splitlines()
        self.assertEqual(len(block), 15)
        self.assertIn("more locations cut", text)

    def test_only_calls_edges_into_the_symbol_count_as_callers(self):
        # query edges that call something else, or come from the symbol, are not callers of it.
        self.stub(
            "graphify",
            'case "$1" in explain) exit 4;; query) printf '
            "'EDGE other() --calls [EXTRACTED context=call]--> helper() at=src/x.py:L9\\n"
            "EDGE target() --calls [EXTRACTED context=call]--> helper() at=src/a.py:L1\\n'; exit 0;; esac",
        )
        self.brief_map("target")
        self.assertNotIn("src/x.py:9", self.read_map())


class FillBriefsGateTest(SandboxTestCase):
    def test_refuses_without_a_map(self):
        r = run(
            FILL_BRIEFS,
            *("--repo", "o/r", "--pr", "1", "--issue", "2", "--round", "x", "--role", "k=K=f"),
        )
        self.assertEqual(r.returncode, 2)
        self.assertIn("run brief_map.py first", r.stderr)

    def test_no_map_reason_is_written_into_the_brief(self):
        home = tempfile.mkdtemp()
        os.makedirs(os.path.join(home, ".hermes", "cache", "scratch"))
        # --no-map and the role check call gh: stub the PR file list (docs-only) and the pulls endpoint.
        stub_bin = os.path.join(home, "bin")
        os.makedirs(stub_bin)
        with open(os.path.join(stub_bin, "gh"), "w") as f:
            f.write(
                "#!/bin/sh\n"
                'case "$*" in *files*) echo \'[{"filename":"CHANGELOG.md","additions":1,"deletions":0}]\';;'
                ' *contents*) echo "gh: Not Found (HTTP 404)" >&2; exit 1;; *pulls*) echo \'{"base":{"ref":"main"}}\';; *) echo CHANGELOG.md;; esac\n'
            )
        os.chmod(os.path.join(stub_bin, "gh"), 0o755)
        try:
            env = self.sandbox_env(HOME=home, PATH=stub_bin + os.pathsep + os.environ["PATH"])
            r = run(
                FILL_BRIEFS,
                *("--repo", "o/r", "--pr", "1", "--issue", "2", "--round", "x", "--role", "alignment=Alignment=f"),
                *("--role", "security=Security=f"),
                *("--no-map", "docs only"),
                env=env,
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(os.path.join(home, ".hermes", "cache", "scratch", "rb-alignment-1.md")) as f:
                text = f.read()
            self.assertIn("No code map: docs only", text)
            self.assertIn("## Graphify: when to use it", text)
        finally:
            shutil.rmtree(home)

    def test_usage_card_is_at_most_8_lines(self):
        spec = importlib.util.spec_from_file_location("fill_briefs", FILL_BRIEFS)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        lines = mod.USAGE_CARD.splitlines()
        self.assertLessEqual(len(lines), 8)
        text = "\n".join(lines)
        self.assertIn("Exit 3", text)
        self.assertIn("Exit 4", text)
        self.assertIn("stale graph: use grep", text)


if __name__ == "__main__":
    unittest.main()
