"""Tests for the replay set runner. Run: python3 -m unittest discover features/replay-set"""

import contextlib
import glob
import io
import json
import os
import sys
import tempfile
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "agent-review-gate", "scripts", "tests"))

import replay  # noqa: E402
from sandbox import SandboxTestCase  # noqa: E402

CASES = json.load(open(os.path.join(HERE, "cases.json")))


def by_id(case_id):
    return next(c for c in CASES if c["id"] == case_id)


class CaseFileTest(SandboxTestCase):
    def test_v2_has_11_bug_and_5_clean_cases(self):
        self.assertEqual(sum(bool(c["match"]) for c in CASES), 11)
        self.assertEqual([c["expect"] for c in CASES if not c["match"]], ["PASS"] * 5)
        self.assertEqual(len({c["id"] for c in CASES}), len(CASES))
        for c in CASES:
            self.assertRegex(c["head"], r"^[0-9a-f]{40}$")
            self.assertRegex(c["base"], r"^[0-9a-f]{40}$")


class BriefTest(SandboxTestCase):
    def test_blind_brief_hides_the_bug_and_the_fix(self):
        template, _ = replay.brief_template("HEAD")
        case = by_id("loopview-405")
        text = replay.fill(template, case, "/c", "/d.diff", "ticket body")
        self.assertIn("Replay mode", text)
        self.assertIn("/d.diff", text)
        self.assertNotIn(case["bug"], text)
        self.assertNotIn("6b43701", text)
        self.assertNotIn("{pr}", text)


class ScoreTest(SandboxTestCase):
    def test_catch_needs_changes_and_a_matching_blocker(self):
        case = by_id("loopview-405")
        self.assertEqual(
            replay.score(case, "Software dev: CHANGES\nBlocker: src/hermes.rs:39 no tool_name check."),
            ("CHANGES", True),
        )
        self.assertEqual(
            replay.score(case, "Software dev: CHANGES\nBlocker: a typo.\nFollow-up: tool_name."), ("CHANGES", False)
        )
        self.assertEqual(replay.score(case, "Software dev: PASS\nFollow-up: tool_name."), ("PASS", False))

    def test_format_line_copy_is_not_a_verdict(self):
        self.assertEqual(replay.score(by_id("loopview-407"), "Software dev: PASS | CHANGES\nx: PASS"), ("PASS", False))


# v2 cases: two hand-written correct Blocker lines (different wording) and one Blocker on another issue.
V2_ANSWERS = {
    "software-factory-113": (
        "Blocker: gate.py patch_of uses git patch-id --stable, which ignores whitespace changes.",
        "- Blocker: a re-indent pushed after a PASS keeps the PASS, the id does not change.",
        "Blocker: the test for the merge path has no assert on the CI state.",
    ),
    "software-factory-104": (
        "Blocker: .github/workflows/pr-body.yml job grants only contents: read; it needs issues: read.",
        "* Blocker: the caller job lacks the permission to read the issue, so the run fails at startup_failure.",
        "Blocker: pr_acceptance.py does not strip HTML comments across lines.",
    ),
    "software-factory-117": (
        "Blocker: the schema makes first_reject_cause and model_served required, so validation fails.",
        "Blocker: older verdict records written before this PR now fail the schema.",
        "Blocker: verdict_count.py prints no header row.",
    ),
    "software-factory-118": (
        "Blocker: score() uses re.search, so a Follow-up line that names Blocker is counted.",
        "Blocker: the pattern is not anchored; any line that mentions Blocker counts as a blocker line.",
        "Blocker: the cache key omits the model.",
    ),
    "loopview-414": (
        "Blocker: .github/workflows/pr-body.yml line 14 has `issues: read` at the wrong indent.",
        "Blocker: pr-body.yml is invalid YAML; the job permissions block will not parse.",
        "Blocker: the pin comment says v0.12.0 but the sha has no tag.",
    ),
    "loopview-411-mcp": (
        "Blocker: src/mcp.rs health() uses crate::firstpass::FLOOR, not the floor from the metrics file.",
        "Blocker: the MCP reply hard-codes the 0.9 floor while the TUI reads the configured threshold.",
        "Blocker: rows_json does not sort the repos.",
    ),
}


class V2RegexTest(SandboxTestCase):
    def test_each_v2_regex_matches_two_wordings_and_not_another_bug(self):
        for case_id, (one, two, other) in V2_ANSWERS.items():
            case = by_id(case_id)
            with self.subTest(case=case_id):
                for line in (one, two):
                    self.assertEqual(replay.score(case, "Software dev: CHANGES\n" + line), ("CHANGES", True))
                self.assertEqual(replay.score(case, "Software dev: CHANGES\n" + other), ("CHANGES", False))


class RealAnswerTest(SandboxTestCase):
    """Real reviewer answer from the first run (5d990c5a0ea7, software-factory-33)."""

    def real_answer(self):
        with open(os.path.join(HERE, "fixtures", "software-factory-33-old.json")) as f:
            return json.load(f)["answer"]

    def test_case_33_regex_matches_os_system_alone(self):
        # Regression guard, passes on main: the JSON escapes decode to a correct regex.
        # Only os.system here: subprocess would match too and hide the bug.
        case = by_id("software-factory-33")
        self.assertRegex("Blocker: os.system('rm -rf x') passes the guard.", case["match"])

    def test_box_prefixed_blocker_line_counts(self):
        # Defect 2: a box prefix before Blocker made score() skip the line.
        case = by_id("loopview-405")
        answer = "│ Software dev: CHANGES\n│ Blocker: src/hermes.rs:39 tool_name is not checked."
        self.assertEqual(replay.score(case, answer), ("CHANGES", True))

    def test_real_first_run_answer_for_33_is_caught(self):
        case = by_id("software-factory-33")
        self.assertEqual(replay.score(case, self.real_answer()), ("CHANGES", True))


class CacheTest(SandboxTestCase):
    def test_entry_written_under_old_scorer_is_rescored(self):
        # Old entry: raw answer plus a stale score (caught False). The new scorer must win.
        _, version = replay.brief_template("HEAD")
        path = os.path.join(replay.cache_dir(), version[:12], "software-factory-33.1.json")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(os.path.join(HERE, "fixtures", "software-factory-33-old.json")) as f:
            answer = json.load(f)["answer"]
        with open(path, "w") as f:
            json.dump({"case": "software-factory-33", "answer": answer, "verdict": "CHANGES", "caught": False}, f)

        def runner(case, brief):
            raise AssertionError("must come from the cache")

        with mock.patch.object(replay, "MODEL", "claude-haiku-4-5"):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                replay.main(["--case", "software-factory-33"], runner=runner)
        self.assertIn("catch rate: 1/1", out.getvalue())

    def test_two_models_get_two_cache_entries(self):
        calls = []

        def runner(case, brief):
            calls.append(case["id"])
            return "x: PASS"

        for model in ("model-a", "model-b"):
            with mock.patch.object(replay, "MODEL", model), contextlib.redirect_stdout(io.StringIO()):
                replay.main(["--case", "loopview-407"], runner=runner)
        self.assertEqual(len(calls), 2)


class ErrorTest(SandboxTestCase):
    def test_crashed_reviewer_is_an_error_not_a_miss(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        fake = os.path.join(tmp.name, "hermes")
        with open(fake, "w") as f:
            f.write("#!/bin/sh\nexit 1\n")
        os.chmod(fake, 0o755)
        with (
            mock.patch.dict(os.environ, {"PATH": tmp.name + os.pathsep + os.environ["PATH"]}),
            mock.patch.object(replay, "prepare", return_value=(tmp.name, "diff", "ticket")),
        ):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = replay.main(["--case", "loopview-405", "--against", "HEAD"])
        text = out.getvalue()
        self.assertEqual(code, 0)
        self.assertIn("loopview-405: error", text)
        self.assertIn("errors: 1", text)
        self.assertIn("catch rate: 0/0", text)
        self.assertNotIn("STOP", text)
        cached = glob.glob(os.path.join(replay.cache_dir(), "**", "*.json"), recursive=True)
        self.assertEqual(cached, [])


class RunTest(SandboxTestCase):
    def run_main(self, argv, runner):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = replay.main(argv, runner=runner)
        return code, out.getvalue()

    def test_one_command_prints_both_rates_and_caches(self):
        calls = []

        def runner(case, brief):
            calls.append(case["id"])
            if case["id"] == "loopview-405":
                return "Software dev: CHANGES\nBlocker: src/hermes.rs:39 tool_name is not checked."
            return "x: CHANGES\nBlocker: something." if case["id"] == "loopview-407" else "x: PASS"

        code, out = self.run_main([], runner)
        self.assertEqual(code, 0)
        self.assertIn("catch rate: 1/11 (9%)", out)
        self.assertIn("false CHANGES rate: 1/5 (20%)", out)
        self.assertIn("cost: 16 new runs", out)
        self.assertEqual(len(calls), 16)
        _, out = self.run_main([], runner)
        self.assertEqual(len(calls), 16, "second run must come from the cache")
        self.assertIn("cost: 0 new runs", out)

    def test_rerun_rule_stops_on_two_misses_in_three(self):
        def runner(case, brief):
            old = "new arm" not in brief
            return "x: CHANGES\nBlocker: tool_name missing." if old else "x: PASS"

        def fake_template(ref):
            text = "Review {pr}." + ("" if ref == "OLD" else " new arm")
            return text, ref * 8

        orig = replay.brief_template
        replay.brief_template = fake_template
        try:
            code, out = self.run_main(["--brief", "NEW", "--against", "OLD", "--case", "loopview-405"], runner)
        finally:
            replay.brief_template = orig
        self.assertEqual(code, 1)
        self.assertIn("STOP: the new arm misses loopview-405 (3 misses in 3)", out)
        self.assertIn("cost: 4 new runs", out)
