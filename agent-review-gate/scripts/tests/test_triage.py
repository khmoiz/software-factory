"""Tests for agent-review-gate/scripts/triage.py. Run: python3 -m unittest discover agent-review-gate/scripts/tests"""

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

import triage  # noqa: E402

FIXTURES = os.path.join(HERE, "fixtures")
RULES = triage.load_rules(os.path.join(FIXTURES, "review-rules.toml"))


def files(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as fh:
        return json.load(fh)


from sandbox import SandboxTestCase  # noqa: E402


class LevelFixtureTests(SandboxTestCase):
    def check(self, name, expect):
        self.assertEqual(triage.triage(files(name), RULES)["level"], expect)

    def test_s0_docs(self):
        self.check("triage_s0.json", "S0")

    def test_s1_tooling(self):
        self.check("triage_s1.json", "S1")

    def test_s2_screen(self):
        self.check("triage_s2.json", "S2")

    def test_s3_data(self):
        self.check("triage_s3.json", "S3")

    def test_s4_exec(self):
        self.check("triage_s4.json", "S4")

    def test_unknown_path_falls_to_default(self):
        self.check("triage_unknown.json", "S2")


class RuleTests(SandboxTestCase):
    def test_highest_level_wins(self):
        self.assertEqual(triage.triage(["README.md", "src/actions.rs"], RULES)["level"], "S4")

    def test_release_base_is_top_level(self):
        self.assertEqual(triage.triage(["README.md"], RULES, base="release/v0.4")["level"], "S4")
        self.assertEqual(triage.triage(["README.md"], RULES, base="origin/release/v0.4")["level"], "S4")
        self.assertEqual(triage.triage(["README.md"], RULES, base="main")["level"], "S0")
        self.assertEqual(triage.triage(["README.md"], RULES, base="origin/main")["level"], "S0")
        self.assertEqual(triage.triage(["README.md"], RULES, base="dev")["level"], "S0")

    def test_empty_list_is_default(self):
        self.assertEqual(triage.triage([], RULES)["level"], "S2")

    def test_globs(self):
        self.assertTrue(triage.glob_re("**/*.md").fullmatch("docs/a/b.md"))
        self.assertTrue(triage.glob_re("**/*.md").fullmatch("README.md"))
        self.assertFalse(triage.glob_re("**/*.md").fullmatch("src/a.rs"))
        self.assertFalse(triage.glob_re("src/*.rs").fullmatch("src/a/b.rs"))
        self.assertTrue(triage.glob_re("docs/**").fullmatch("docs/x/y.png"))

    def test_rules_file_has_all_five_levels(self):
        self.assertEqual(sorted(RULES["levels"]), ["S0", "S1", "S2", "S3", "S4"])

    def test_render_starts_with_level(self):
        text = triage.render(triage.triage(["src/actions.rs"], RULES))
        self.assertTrue(text.startswith("S4 exec"))

    def test_trust_files_are_s4(self):
        for path in (".github/review-rules.toml", "scripts/triage.py", "scripts/pr_report.py"):
            self.assertEqual(triage.triage([path], RULES)["level"], "S4", path)

    def test_workflow_file_takes_higher_level_than_tooling(self):
        # .github/** is S1 and .github/workflows/** is S4; the higher level must win.
        self.assertEqual(triage.file_level(".github/workflows/x.yml", RULES), "S4")
        self.assertEqual(triage.triage([".github/workflows/x.yml"], RULES)["level"], "S4")

    def test_renamed_file_matches_previous_filename(self):
        items = [{"filename": "docs/moved.md", "previous_filename": "src/actions.rs"}]
        self.assertEqual(triage.triage(triage.changed_paths(items), RULES)["level"], "S4")

    def test_plain_file_has_no_previous_name(self):
        items = [{"filename": "README.md"}]
        self.assertEqual(triage.changed_paths(items), ["README.md"])

    def test_render_lists_role_model_pairs(self):
        text = triage.render(triage.triage(["src/actions.rs"], RULES))
        self.assertIn("  security: opus", text)
        self.assertIn("  AI dev: haiku", text)

    def test_every_level_has_one_model_per_role(self):
        for name, spec in RULES["levels"].items():
            self.assertEqual(set(spec["models"]), set(spec["reviewers"]), name)

    def test_models_must_match_reviewers(self):
        bad = {
            "default": "S0",
            "levels": {
                "S0": {
                    "name": "docs",
                    "paths": ["*.md"],
                    "reviewers": ["security"],
                    "qa": [],
                    "models": {"alignment": "haiku"},
                }
            },
        }
        with self.assertRaises(ValueError):
            triage.validate_rules(bad)

    def test_json_carries_pr_and_base(self):
        result = triage.build_result(80, "main", ["src/actions.rs"], RULES)
        self.assertEqual(result["pr"], 80)
        self.assertEqual(result["base"], "main")
        self.assertEqual(result["models"]["security"], "opus")
        self.assertIsNone(triage.build_result(None, "dev", [], RULES)["pr"])


SMALL_RULES = dict(RULES, small_diff=triage.validate_small({}))
S4_FULL = ["UI/UX", "software dev", "alignment", "AI dev", "security"]


class SmallDiffTests(SandboxTestCase):
    def test_two_line_workflow_change_at_s4_needs_two_roles(self):
        result = triage.triage([".github/workflows/ci.yml"], SMALL_RULES, lines=2)
        self.assertEqual(result["level"], "S4")
        self.assertTrue(result["small_diff"])
        self.assertEqual(result["reviewers"], ["security", "alignment"])
        self.assertEqual(result["models"], {"security": "opus", "alignment": "haiku"})
        self.assertEqual(result["qa"], RULES["levels"]["S4"]["qa"])

    def test_eleven_line_workflow_change_at_s4_needs_full_set(self):
        result = triage.triage([".github/workflows/ci.yml"], SMALL_RULES, lines=11)
        self.assertFalse(result["small_diff"])
        self.assertEqual(result["reviewers"], S4_FULL)

    def test_small_change_to_rules_file_needs_full_set(self):
        result = triage.triage([".github/review-rules.toml"], SMALL_RULES, lines=2)
        self.assertEqual(result["level"], "S4")
        self.assertFalse(result["small_diff"])
        self.assertEqual(result["reviewers"], S4_FULL)

    def test_small_change_to_triage_py_needs_full_set(self):
        result = triage.triage(["scripts/triage.py"], SMALL_RULES, lines=1)
        self.assertFalse(result["small_diff"])
        self.assertEqual(result["reviewers"], S4_FULL)

    def test_local_checks_is_never_small_and_other_file_stays_small(self):
        # The rule (2 lines of local-checks.toml) and its control (2 lines of another file).
        result = triage.triage([".github/local-checks.toml"], SMALL_RULES, lines=2)
        full = triage.triage([".github/local-checks.toml"], SMALL_RULES, lines=None)
        self.assertFalse(result["small_diff"])
        self.assertEqual(result["reviewers"], full["reviewers"])
        self.assertEqual(result["models"], full["models"])
        control = triage.triage(["scripts/tool.py"], SMALL_RULES, lines=2)
        self.assertTrue(control["small_diff"])
        self.assertEqual(control["reviewers"], ["security", "alignment"])

    def test_release_base_is_never_small(self):
        result = triage.triage([".github/workflows/ci.yml"], SMALL_RULES, base="release/v0.4", lines=2)
        self.assertFalse(result["small_diff"])
        self.assertEqual(result["reviewers"], S4_FULL)

    def test_threshold_is_inclusive(self):
        self.assertTrue(triage.triage(["src/actions.rs"], SMALL_RULES, lines=10)["small_diff"])
        self.assertFalse(triage.triage(["src/actions.rs"], SMALL_RULES, lines=None)["small_diff"])

    def test_absent_table_keeps_full_set(self):
        self.assertIsNone(RULES["small_diff"])
        result = triage.triage([".github/workflows/ci.yml"], RULES, lines=2)
        self.assertFalse(result["small_diff"])
        self.assertEqual(result["reviewers"], S4_FULL)

    def test_custom_small_reviewers_and_models(self):
        rules = dict(
            RULES,
            small_diff=triage.validate_small({"max_lines": 3, "reviewers": ["AI dev"], "models": {"AI dev": "sonnet"}}),
        )
        result = triage.triage(["src/actions.rs"], rules, lines=3)
        self.assertEqual(result["reviewers"], ["AI dev"])
        self.assertEqual(result["models"], {"AI dev": "sonnet"})

    def test_changed_lines_sums_additions_and_deletions(self):
        items = [
            {"filename": "a.md", "additions": 3, "deletions": 4},
            {"filename": "b.md", "additions": 1, "deletions": 0},
        ]
        self.assertEqual(triage.changed_lines(items), 8)
        result = triage.build_result(7, "main", ["a.md", "b.md"], SMALL_RULES, triage.changed_lines(items))
        self.assertEqual(result["changed_lines"], 8)
        self.assertTrue(result["small_diff"])

    def test_small_diff_render_line(self):
        text = triage.render(triage.triage([".github/workflows/ci.yml"], SMALL_RULES, lines=2))
        self.assertIn("Small diff: 2 changed lines", text)

    def test_bad_small_diff_tables_are_rejected(self):
        for bad in (
            {"max_lines": -1},
            {"max_lines": True},
            {"reviewers": []},
            {"reviewers": ["UI/UX"]},
            {"models": {"security": "opus"}},
        ):
            with self.assertRaises(ValueError, msg=str(bad)):
                triage.validate_small(bad)


class RulesFileTests(SandboxTestCase):
    def test_missing_rules_file_exits_nonzero_with_message(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as cm:
            triage.main(["--base", "main", "--rules", "/nonexistent/review-rules.toml"])
        self.assertEqual(cm.exception.code, 2)
        self.assertIn("rules file not found: /nonexistent/review-rules.toml", err.getvalue())


class ReasonTests(SandboxTestCase):
    def test_reason_names_top_file_and_glob(self):
        result = triage.triage(["README.md", "src/actions.rs"], RULES)
        self.assertEqual(result["reason"], {"file": "src/actions.rs", "glob": "src/actions.rs"})

    def test_top_level_tie_reason_names_first_file_in_sort_order(self):
        result = triage.triage(["src/zeta.rs", "src/actions.rs"], RULES)
        self.assertEqual(result["level"], "S4")
        self.assertEqual(result["reason"]["file"], "src/actions.rs")

    def test_reason_glob_is_the_matched_pattern(self):
        result = triage.triage([".github/workflows/x.yml"], RULES)
        self.assertEqual(result["reason"], {"file": ".github/workflows/x.yml", "glob": ".github/workflows/**"})

    def test_reason_for_default_file_has_no_glob(self):
        self.assertEqual(triage.triage(["notes.bin"], RULES)["reason"], {"file": "notes.bin", "glob": None})

    def test_reason_for_release_base_and_empty_list(self):
        self.assertEqual(
            triage.triage(["README.md"], RULES, base="release/v0.4")["reason"],
            {"file": None, "glob": "release/*"},
        )
        self.assertEqual(triage.triage([], RULES)["reason"], {"file": None, "glob": None})

    def test_render_shows_reason_line(self):
        text = triage.render(triage.triage(["README.md", "src/actions.rs"], RULES))
        self.assertIn("Reason: src/actions.rs matched src/actions.rs", text)

    def test_json_matched_levels_lists_every_level_with_roles(self):
        result = triage.triage(["README.md", "src/actions.rs"], RULES)
        by_level = {m["level"]: m for m in result["matched_levels"]}
        self.assertEqual(sorted(by_level), ["S0", "S4"])
        self.assertEqual(by_level["S0"]["reviewers"], ["alignment"])
        self.assertEqual(by_level["S0"]["qa"], ["ste-lint", "links"])
        self.assertEqual(by_level["S0"]["models"], {"alignment": "haiku"})
        self.assertEqual(by_level["S4"]["models"]["security"], "opus")

    def test_json_keeps_existing_keys(self):
        result = triage.build_result(5, "main", ["src/actions.rs"], RULES)
        for key in ("pr", "base", "level", "name", "files", "reviewers", "qa", "models"):
            self.assertIn(key, result)


class BaseRefTests(SandboxTestCase):
    def git(self, cwd, *args):
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
            cwd=cwd,
            check=True,
            capture_output=True,
        )

    def test_base_with_workflow_change_is_s4(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        self.git(tmp, "init", "-q", "-b", "main")
        os.makedirs(os.path.join(tmp, ".github", "workflows"))
        with open(os.path.join(tmp, "README.md"), "w", encoding="utf-8") as fh:
            fh.write("x\n")
        self.git(tmp, "add", "README.md")
        self.git(tmp, "commit", "-q", "-m", "base")
        self.git(tmp, "checkout", "-q", "-b", "feat")
        with open(os.path.join(tmp, ".github", "workflows", "ci.yml"), "w", encoding="utf-8") as fh:
            fh.write("on: push\n")
        self.git(tmp, "add", ".github/workflows/ci.yml")
        self.git(tmp, "commit", "-q", "-m", "wf")
        cwd = os.getcwd()
        os.chdir(tmp)
        self.addCleanup(os.chdir, cwd)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = triage.main(["--base", "main", "--rules", os.path.join(FIXTURES, "review-rules.toml"), "--json"])
        self.assertEqual(code, 0)
        result = json.loads(out.getvalue())
        self.assertEqual(result["level"], "S4")
        self.assertEqual(result["base"], "main")
        self.assertEqual(result["reason"], {"file": ".github/workflows/ci.yml", "glob": ".github/workflows/**"})

    def test_base_small_workflow_change_is_two_roles(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        self.git(tmp, "init", "-q", "-b", "main")
        os.makedirs(os.path.join(tmp, ".github", "workflows"))
        ci = os.path.join(tmp, ".github", "workflows", "ci.yml")
        with open(ci, "w", encoding="utf-8") as fh:
            fh.write("on: push\njobs: {}\n")
        self.git(tmp, "add", ".github/workflows/ci.yml")
        self.git(tmp, "commit", "-q", "-m", "base")
        self.git(tmp, "checkout", "-q", "-b", "feat")
        with open(ci, "w", encoding="utf-8") as fh:
            fh.write("on: pull_request\njobs: {}\n")
        self.git(tmp, "commit", "-q", "-am", "pin")
        with open(os.path.join(FIXTURES, "review-rules.toml"), encoding="utf-8") as fh:
            rules_text = fh.read()
        rules_path = os.path.join(tmp, "rules.toml")
        with open(rules_path, "w", encoding="utf-8") as fh:
            fh.write(rules_text + "\n[small_diff]\n")
        cwd = os.getcwd()
        os.chdir(tmp)
        self.addCleanup(os.chdir, cwd)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = triage.main(["--base", "main", "--rules", rules_path, "--json"])
        self.assertEqual(code, 0)
        result = json.loads(out.getvalue())
        self.assertEqual(result["level"], "S4")
        self.assertEqual(result["changed_lines"], 2)
        self.assertTrue(result["small_diff"])
        self.assertEqual(result["reviewers"], ["security", "alignment"])


if __name__ == "__main__":
    unittest.main()
