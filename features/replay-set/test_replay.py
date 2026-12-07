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

    def test_replay_brief_has_ticket_line_and_issue_command(self):
        template, _ = replay.brief_template("HEAD")
        case = dict(by_id("loopview-405"), issue=174)
        text = replay.fill(template, case, "/c", "/d.diff", "ticket body")
        self.assertIn("(ticket: issue #174)", text)
        self.assertIn("gh issue view 174 -R " + case["repo"], text)
        self.assertNotIn("{ticket}", text)


class ScoreTest(SandboxTestCase):
    def test_catch_needs_changes_and_a_matching_blocker(self):
        case = by_id("loopview-405")
        self.assertEqual(
            replay.score(case, "Software dev: CHANGES\nBlocker: src/hermes.rs:39 no tool_name column check."),
            ("CHANGES", True),
        )
        self.assertEqual(
            replay.score(case, "Software dev: CHANGES\nBlocker: a typo.\nFollow-up: tool_name."), ("CHANGES", False)
        )
        self.assertEqual(replay.score(case, "Software dev: PASS\nFollow-up: tool_name."), ("PASS", False))

    def test_format_line_copy_is_not_a_verdict(self):
        self.assertEqual(replay.score(by_id("loopview-407"), "Software dev: PASS | CHANGES\nx: PASS"), ("PASS", False))


# Each bug case: three correct Blocker lines (different wording), then two wrong but close ones (same file, other cause).
ANSWERS = {
    "loopview-405": (
        "Blocker: src/hermes.rs:39 the tool_name column is not checked on older dbs.",
        "- Blocker: an older messages table has no tool_name, so the query fails with no such column.",
        "Blocker: the session read selects messages.tool_name without a probe; old databases fail.",
        "Blocker: src/hermes.rs:39 tool_name is shown raw in the session list.",
        "Blocker: src/hermes.rs tool_name values are not escaped in the JSON output.",
    ),
    "software-factory-95": (
        "Blocker: the stored verdict records do not carry the first-pass result.",
        "Blocker: backfill counts first pass right, but first_pass is never written to the record.",
        "Blocker: gate.py record writer omits the first_pass field.",
        "Blocker: gate.py backfill writes the first-pass count to stdout with no header.",
        "Blocker: gate.py backfill has no --limit flag, so it writes every first-pass record.",
    ),
    "loopview-411": (
        "Blocker: src/firstpass.rs records without first_pass are skipped with no count, so the rate is wrong.",
        "Blocker: PRs with no verdict are dropped silently and nothing reports how many.",
        "Blocker: load() ignores rows where first_pass is null and does not say so; the rate is off.",
        "Blocker: src/firstpass.rs skips the header row when it parses the verdict file.",
        "Blocker: src/firstpass.rs counts a PR with no verdict file as an error and exits.",
    ),
    "software-factory-33": (
        "Blocker: os.system('rm -rf x') in a code payload passes the guard.",
        "Blocker: 'rm file -r' with the flag after the path is not blocked.",
        "Blocker: a subprocess call that runs rm -rf in the code field is allowed.",
        "Blocker: no_recursive_delete.py subprocess import is unused.",
        "Blocker: no_recursive_delete.py blocks 'rm -r -f' but the error message names the wrong flag.",
    ),
    "software-factory-62": (
        "Blocker: gh_body_lint.py keeps the equals sign in -F=good.md, so the path is wrong.",
        "Blocker: the joined flag form --body-file=x is read with the = in the path.",
        "Blocker: a bare pushd with no argument swaps the dirs, and the lint does not model it.",
        "Blocker: gh_body_lint.py -F reads the file relative to the wrong folder after popd.",
        "Blocker: gh_body_lint.py pushd -q sub resolves to -q as the path.",
    ),
    "software-factory-113": (
        "Blocker: gate.py patch_of uses git patch-id --stable, which ignores whitespace changes.",
        "- Blocker: a re-indent pushed after a PASS keeps the PASS, the id does not change.",
        "Blocker: whitespace-only edits give the same patch id, so a stale PASS survives.",
        "Blocker: gate.py:120 a path with a tab indent breaks the base-merge check.",
        "Blocker: gate.py patch-id runs on the wrong base commit, so a merge drops the PASS.",
    ),
    "software-factory-104": (
        "Blocker: .github/workflows/pr-body.yml job grants only contents: read; it needs issues: read.",
        "* Blocker: the caller job lacks the permission to read the issue, so the run fails at startup_failure.",
        "Blocker: the workflow token cannot read the issue, so the reusable workflow never starts.",
        "Blocker: pr_acceptance.py reads the issue body but never checks the permission of the author.",
        "Blocker: .github/workflows/pr-body.yml job has no timeout, so a hung run never fails.",
    ),
    "software-factory-117": (
        "Blocker: the schema makes first_reject_cause and model_served required, so validation fails.",
        "Blocker: older verdict records written before this PR now fail the schema.",
        "Blocker: verdict lines that exist before this change fail validation.",
        "Blocker: verdict-record.schema.json model_served enum lacks haiku, so a required field fails for new records.",
        "Blocker: the schema marks first_reject_cause optional, but gate.py writes it as null and fails validation.",
    ),
    "software-factory-118": (
        "Blocker: score() uses re.search, so a Follow-up line that names Blocker is counted.",
        "Blocker: the pattern is not anchored; any line that mentions Blocker counts as a blocker line.",
        "Blocker: a quoted Blocker inside prose is scored as a real Blocker line.",
        "Blocker: replay.py:160 the cache key omits the model, so a false hit returns another model's answer.",
        "Blocker: replay.py score() reads the verdict with re.search and misses a bold PASS.",
    ),
    "loopview-414": (
        "Blocker: .github/workflows/pr-body.yml line 14 has `issues: read` at the wrong indent.",
        "Blocker: pr-body.yml is invalid YAML; the job permissions block will not parse.",
        "Blocker: the permissions block is mis-indented, so GitHub cannot parse the workflow.",
        "Blocker: pr-body.yml issues: read is at the right indent, but the job lacks contents: read.",
        "Blocker: pr-body.yml the issues: read permission is not needed in this repo; remove it.",
    ),
    "loopview-411-mcp": (
        "Blocker: src/mcp.rs health() uses crate::firstpass::FLOOR, not the floor from the metrics file.",
        "Blocker: the MCP reply hard-codes the 0.9 floor while the TUI reads the configured threshold.",
        "Blocker: mcp health ignores the threshold from metrics.",
        "Blocker: src/mcp.rs health() times out after 0.9 seconds on a slow disk.",
        "Blocker: src/mcp.rs health() shows the floor row for repos that have no verdicts.",
    ),
}


class RegexTest(SandboxTestCase):
    def test_every_bug_regex_matches_three_wordings_and_no_close_wrong_line(self):
        self.assertEqual(set(ANSWERS), {c["id"] for c in CASES if c["match"]})
        for case_id, lines in ANSWERS.items():
            case = by_id(case_id)
            for i, line in enumerate(lines):
                with self.subTest(case=case_id, line=line):
                    want = ("CHANGES", i < 3)
                    self.assertEqual(replay.score(case, "Software dev: CHANGES\n" + line), want)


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
        answer = "│ Software dev: CHANGES\n│ Blocker: src/hermes.rs:39 the tool_name column is not checked."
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
                return "Software dev: CHANGES\nBlocker: src/hermes.rs:39 the tool_name column is not checked."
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
