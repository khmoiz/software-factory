"""Tests for first_reject_cause and model_served (gate.py) and verdict_count.py. Run: python3 -m unittest discover agent-review-gate/scripts/tests"""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

import gate  # noqa: E402
import verdict_count  # noqa: E402
from sandbox import SandboxTestCase  # noqa: E402
from test_gate import OK_STATUS, SCHEMA, gate_run, pr41, schema_errors  # noqa: E402
from test_pr_report import comment  # noqa: E402


class VerdictFactsTests(unittest.TestCase):
    def test_cause_and_model_keep_no_trailing_punctuation(self):
        comments = [comment(1, "Security: CHANGES\nCause: failed-run.\nModel: claude-opus-5-5.\nB: a.rs:1 bad")]
        cause, models = gate.verdict_facts(comments)
        self.assertEqual(cause, "failed-run")
        self.assertEqual(models, {"security": "claude-opus-5-5"})

    def test_cause_from_first_changes_comment(self):
        comments = [
            comment(1, "Security: CHANGES\nCause: wrong-data\nB: a.rs:1 bad"),
            comment(2, "Security: CHANGES\nCause: ui\nB: b.rs:2 bad"),
        ]
        cause, models = gate.verdict_facts(comments)
        self.assertEqual(cause, "wrong-data")

    def test_changes_without_cause_line_is_other(self):
        cause, _ = gate.verdict_facts([comment(1, "Security: CHANGES\nB: a.rs:1 bad")])
        self.assertEqual(cause, "other")

    def test_unknown_cause_tag_is_other(self):
        cause, _ = gate.verdict_facts([comment(1, "Security: CHANGES\nCause: lint\nB: a.rs:1 bad")])
        self.assertEqual(cause, "other")

    def test_pass_only_has_null_cause(self):
        cause, _ = gate.verdict_facts([comment(1, "Security: PASS")])
        self.assertIsNone(cause)

    def test_model_from_footer_per_role(self):
        comments = [comment(1, "Security: PASS\nModel: opus"), comment(2, "AI dev: PASS")]
        _, models = gate.verdict_facts(comments)
        self.assertEqual(models, {"security": "opus", "ai dev": None})

    def test_bot_comments_are_ignored(self):
        bot = comment(1, "Security: CHANGES\nCause: security", login="bot", kind="Bot")
        cause, models = gate.verdict_facts([bot])
        self.assertIsNone(cause)
        self.assertEqual(models, {})


class RecordFieldsTests(SandboxTestCase):
    def test_gate_record_has_cause_and_model_and_matches_schema(self):
        # uses the shared gate test fixture: one CHANGES role with cause and model footer
        path = os.path.join(self.sandbox, "v.jsonl")
        body = "Security: CHANGES\nCause: missed-item\nModel: opus\nB: a.rs:1 bad"
        data = pr41()
        data["comments"] = [comment(900, body)]
        gate_run(data, OK_STATUS, verdicts=path)
        with open(path, encoding="utf-8") as fh:
            rec = json.loads(fh.read().splitlines()[0])
        self.assertEqual(rec["first_reject_cause"], "missed-item")
        self.assertEqual(rec["model_served"]["security"], "opus")
        with open(SCHEMA, encoding="utf-8") as fh:
            schema = json.load(fh)
        self.assertEqual(schema_errors(rec, schema), [])


class OldShapeSchemaTests(unittest.TestCase):
    def test_old_record_without_cause_or_model_passes_schema(self):
        # verdict lines written before the cause/model fields must still validate
        rec = {
            "repo": "o/r",
            "pr": 41,
            "head": "a" * 40,
            "round": {"Security": 1},
            "roles": {"Security": "PASS"},
            "first_pass": True,
            "time": "2026-01-01T00:00:00Z",
        }
        with open(SCHEMA, encoding="utf-8") as fh:
            schema = json.load(fh)
        self.assertEqual(schema_errors(rec, schema), [])


class VerdictCountTests(unittest.TestCase):
    def test_counts_causes_and_models_per_repo(self):
        recs = [
            {"repo": "o/a", "first_reject_cause": "ui", "model_served": {"Security": "opus", "AI dev": None}},
            {"repo": "o/a", "first_reject_cause": "ui", "model_served": {"Security": "opus"}},
            {"repo": "o/a", "first_reject_cause": None, "model_served": {"Security": None}},
            {"repo": "o/b", "first_reject_cause": "other", "model_served": {}},
        ]
        out = verdict_count.summarise(recs)
        self.assertEqual(out["o/a"]["causes"], {"ui": 2, "null": 1})
        self.assertEqual(out["o/a"]["models"], {"opus": 2, "null": 2})
        self.assertEqual(out["o/b"]["causes"], {"other": 1})

    def test_cli_reads_file_and_prints_lines(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "v.jsonl")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(json.dumps({"repo": "o/a", "first_reject_cause": "ui", "model_served": {"S": "opus"}}) + "\n")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                self.assertEqual(verdict_count.main([path]), 0)
        self.assertIn("o/a", buf.getvalue())
        self.assertIn("ui=1", buf.getvalue())
        self.assertIn("opus=1", buf.getvalue())


class RequiredCauseTests(SandboxTestCase):
    LIST = "missed-item, wrong-data, failed-run, security, process, scope, test-gap, other"

    def test_changes_with_no_cause_is_refused_and_names_the_list(self):
        rc, out = gate_run(pr41([comment(900, "Security: CHANGES\nB: src/a.rs:1 bad name.")]), OK_STATUS)
        self.assertEqual(rc, 1)
        self.assertIn("role Security: missing (a CHANGES verdict needs", out)
        self.assertIn(self.LIST, out)

    def test_bad_cause_is_refused(self):
        rc, out = gate_run(pr41([comment(900, "Security: CHANGES\nCause: ui\nB: src/a.rs:1 bad.")]), OK_STATUS)
        self.assertIn("role Security: missing", out)
        self.assertIn(self.LIST, out)

    def test_valid_cause_is_a_normal_changes(self):
        for tag in ("scope", "test-gap"):
            extra = comment(900, f"Security: CHANGES\nCause: {tag}\nB: src/a.rs:1 bad.")
            rc, out = gate_run(pr41([extra]), OK_STATUS)
            self.assertIn("role Security: CHANGES", out)
            self.assertEqual(gate.verdict_facts([extra])[0], tag)

    def test_later_pass_clears_the_refusal(self):
        roles = gate.no_cause_roles([comment(1, "Security: CHANGES"), comment(2, "Security: PASS")])
        self.assertEqual(roles, frozenset())

    def test_non_member_comment_does_not_change_the_cause_check(self):
        member = comment(1, "Security: CHANGES\nB: a.rs:1 bad")
        outsider = comment(2, "Security: CHANGES\nCause: scope", association="NONE")
        self.assertEqual(gate.no_cause_roles([member, outsider]), frozenset({"security"}))


class BackfillFieldsTests(SandboxTestCase):
    def setUp(self):
        super().setUp()
        cutoff = mock.patch.object(
            gate.pr_report, "gh_api", return_value=json.dumps({"merged_at": "2026-12-07T13:58:14Z"})
        )
        cutoff.start()
        self.addCleanup(cutoff.stop)

    def test_backfill_writes_cause_and_model_and_upgrades_old_record(self):
        path = os.path.join(self.sandbox, "v.jsonl")
        old = {
            "repo": "o/r",
            "pr": 1,
            "head": "a" * 40,
            "round": {},
            "roles": {},
            "first_pass": True,
            "time": "2026-01-01T00:00:00Z",
        }
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(old) + "\n")
        prs = [{"number": 1, "merged_at": "2026-01-01T00:00:00Z", "head": {"sha": "a" * 40}}]
        comments = [comment(1, "Security: CHANGES\nCause: ui\nModel: opus\nB: a.rs:1 bad")]

        def fake_list(p, key=None):
            return prs if "pulls?" in p else comments

        with (
            mock.patch.dict(os.environ, {"FACTORY_VERDICTS": path}),
            mock.patch.object(gate.pr_report, "gh_list", side_effect=fake_list),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(gate.main(["--backfill", "o/r"]), 0)
        with open(path, encoding="utf-8") as fh:
            rec = json.loads(fh.read().splitlines()[0])
        self.assertEqual(rec["first_reject_cause"], "ui")
        self.assertEqual(rec["model_served"], {"security": "opus"})
