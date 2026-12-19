"""Tests for agent-review-gate/scripts/gate.py. Run: python3 -m unittest discover agent-review-gate/scripts/tests"""

import atexit
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

import gate  # noqa: E402
import pr_report  # noqa: E402
from test_pr_report import check, comment, load  # noqa: E402
from test_triage import RULES  # noqa: E402

SCHEMA = os.path.join(HERE, "..", "..", "schemas", "verdict-record.schema.json")
PY_TYPES = {"object": dict, "string": str, "integer": int, "boolean": bool, "null": type(None)}


def schema_errors(value, schema, where="record"):
    """Stdlib check of the keywords the verdict schema uses: type (or a list of types), enum, pattern, minimum,
    properties, required, additionalProperties."""
    errs = []
    types = schema.get("type")
    types = types if isinstance(types, list) or types is None else [types]
    if types and not any(
        isinstance(value, PY_TYPES[t]) and not (t == "integer" and isinstance(value, bool)) for t in types
    ):
        return [f"{where}: expected {'/'.join(types)}"]
    if "enum" in schema and value not in schema["enum"]:
        errs.append(f"{where}: {value!r} not in enum")
    if "pattern" in schema and not re.fullmatch(schema["pattern"], str(value)):
        errs.append(f"{where}: {value!r} does not match {schema['pattern']}")
    if "minimum" in schema and value < schema["minimum"]:
        errs.append(f"{where}: below minimum {schema['minimum']}")
    if types and "object" in types:
        props, extra = schema.get("properties", {}), schema.get("additionalProperties", True)
        errs += [f"{where}: missing {k}" for k in schema.get("required", []) if k not in value]
        for k, v in value.items():
            if k in props:
                errs += schema_errors(v, props[k], f"{where}.{k}")
            elif extra is False:
                errs.append(f"{where}: unexpected key {k}")
            elif isinstance(extra, dict):
                errs += schema_errors(v, extra, f"{where}.{k}")
    return errs


ROLES = ["AI dev", "Security", "Software dev", "Ticket alignment", "UI/UX"]
PLAN = {
    "pr": 41,
    "base": "dev",
    "level": "S3",
    "name": "data",
    "reviewers": ROLES,
    "models": {r: "opus" for r in ROLES},
}


def pr41(extra_comments=(), extra_checks=()):
    return {
        "meta": load("pr41_meta.json"),
        "comments": load("pr41_comments.json") + list(extra_comments),
        "files": load("pr41_files.json"),
        "commits": load("pr41_commits.json"),
        "base_merges": set(),
        "checks": load("pr41_checks.json") + list(extra_checks),
    }


def pushed(data, when):
    """Make the head commit's committer date `when` (the last push)."""
    data["commits"] = [{"sha": "push", "commit": {"message": "fix(gate): push", "committer": {"date": when}}}]
    return data


def timed(cid, body, when, login="reviewer"):
    c = comment(cid, body, login=login)
    c["created_at"] = when
    return c


SCRATCH = tempfile.mkdtemp(prefix="sf94-tests-")
DEFAULT_VERDICTS = os.path.join(
    SCRATCH, "verdicts.jsonl"
)  # every gate run in this module writes here, never the shell value


def _remove_scratch():
    if os.path.exists(DEFAULT_VERDICTS):
        os.unlink(DEFAULT_VERDICTS)
    os.rmdir(SCRATCH)


atexit.register(_remove_scratch)


def gate_run(
    data,
    statuses,
    argv=("41", "--repo", "khmoiz/loopview", "--rules", "r.toml", "--require-status", "local/checks"),
    verdicts=None,
    diff: "str | dict" = "",
    pushed=None,
    plan=PLAN,
    size=(),
):
    def api(path, *a, **k):
        # pushed: {sha: created_at of a suite for PR #41} or {sha: [suite, ...]}, the push time the keep reads
        if path.endswith("/check-suites"):
            t = (pushed or {}).get(path.split("/")[-2])
            suites = t if isinstance(t, list) else [{"created_at": t, "pull_requests": [{"number": 41}]}] if t else []
            return json.dumps({"check_suites": suites})
        return '{"files": []}'

    out = io.StringIO()
    with (
        mock.patch.dict(os.environ, {"FACTORY_VERDICTS": verdicts or DEFAULT_VERDICTS}),
        mock.patch.object(gate.pr_report, "fetch", return_value=data),
        mock.patch.object(gate.pr_report, "gh_list", return_value=statuses),
        mock.patch.object(gate.pr_report, "gh_api", side_effect=api),
        # diff: one text for every head, or {head sha: text} for the live PASS-head fetch
        mock.patch.object(gate, "pr_diff", side_effect=lambda r, b, h: diff[h] if isinstance(diff, dict) else diff),
        mock.patch.object(gate.triage, "build_result", return_value=plan),
        mock.patch.object(gate.triage, "load_rules", return_value={}),
        mock.patch.object(gate.triage, "changed_paths", return_value=[]),
        mock.patch.object(gate, "size_unmet", return_value=list(size)),
        mock.patch.object(gate.os.path, "isfile", return_value=True),
        contextlib.redirect_stdout(out),
    ):
        rc = gate.main(list(argv))
    return rc, out.getvalue()


OK_STATUS = [{"id": 1, "context": "local/checks", "state": "success"}]


from sandbox import SandboxTestCase  # noqa: E402


class GateMainTests(SandboxTestCase):
    def test_all_pass_exits_zero(self):
        rc, out = gate_run(pr41(), OK_STATUS)
        self.assertEqual(rc, 0, out)
        self.assertIn("review gate: pass", out)

    def test_one_changes_prints_role_line(self):
        extra = [comment(900, "Security: CHANGES\nCause: process\nB: src/a.rs:1 bad name.")]
        rc, out = gate_run(pr41(extra), OK_STATUS)
        self.assertEqual(rc, 1)
        self.assertIn("role Security: CHANGES", out)
        self.assertEqual(len(out.strip().splitlines()), 1)

    def test_failing_check_exits_one(self):
        rc, out = gate_run(pr41(extra_checks=[check(999, "lint", conclusion="failure")]), OK_STATUS)
        self.assertEqual(rc, 1)
        self.assertIn("check lint: failure", out)

    def test_own_gate_and_report_checks_are_ignored(self):
        extra = [
            check(998, "review-gate", conclusion="failure"),
            check(997, "gate / review-gate", conclusion="failure"),
            check(996, "report", conclusion="failure"),
        ]
        rc, out = gate_run(pr41(extra_checks=extra), OK_STATUS)
        self.assertEqual(rc, 0, out)

    def test_untrusted_verdicts_are_ignored_and_listed(self):
        extra = [
            comment(900, "Security: CHANGES\nB: a.rs:1 bad", login="stranger", association="NONE"),
            comment(901, "Security: CHANGES\nB: a.rs:1 bad", login="dev2", association="CONTRIBUTOR"),
        ]
        rc, out = gate_run(pr41(extra), OK_STATUS)
        self.assertEqual(rc, 0, out)
        self.assertIn("ignored verdict from stranger (NONE)", out)
        self.assertIn("ignored verdict from dev2 (CONTRIBUTOR)", out)

    def test_untrusted_pass_does_not_clear_owner_changes(self):
        extra = [
            comment(900, "Security: CHANGES\nCause: process\nB: a.rs:1 bad"),
            comment(901, "Security: PASS", login="stranger", association="NONE"),
        ]
        rc, out = gate_run(pr41(extra), OK_STATUS)
        self.assertEqual(rc, 1)
        self.assertIn("role Security: CHANGES", out)

    def test_untrusted_fixed_in_does_not_clear_blocker(self):
        extra = [
            comment(900, "Security: CHANGES\nCause: process\nB: a.rs:1 bad"),
            comment(901, "B1 (a.rs:1): fixed in abc1234", login="stranger", association="NONE"),
        ]
        rc, out = gate_run(pr41(extra), OK_STATUS)
        self.assertEqual(rc, 1)
        self.assertIn("role Security: CHANGES", out)

    def test_owner_override_passes(self):
        extra = [comment(900, "Orchestrator: gate override Security finding is accepted for this doc fix")]
        rc, out = gate_run(pr41(extra + [comment(901, "Security: CHANGES\nB: a.rs:1 bad")]), OK_STATUS)
        self.assertEqual(rc, 0, out)
        self.assertIn("override by reviewer: Security finding is accepted for this doc fix", out)

    def test_override_in_json(self):
        extra = [comment(900, "Orchestrator: gate override accepted risk")]
        rc, out = gate_run(
            pr41(extra + [comment(901, "Security: CHANGES\nB: a.rs:1 bad")]),
            OK_STATUS,
            argv=("41", "--repo", "khmoiz/loopview", "--rules", "r.toml", "--require-status", "local/checks", "--json"),
        )
        data = json.loads(out)
        self.assertEqual(rc, 0)
        self.assertEqual(data["override"]["reason"], "accepted risk")
        self.assertEqual(data["override"]["login"], "reviewer")

    def test_untrusted_override_is_ignored(self):
        extra = [
            comment(900, "Orchestrator: gate override accepted risk", login="stranger", association="NONE"),
            comment(901, "Security: CHANGES\nB: a.rs:1 bad"),
        ]
        rc, out = gate_run(pr41(extra), OK_STATUS)
        self.assertEqual(rc, 1)
        self.assertIn("ignored override from stranger (NONE)", out)
        self.assertNotIn("override by", out)

    def test_missing_local_checks_exits_one(self):
        rc, out = gate_run(pr41(), [])
        self.assertEqual(rc, 1)
        self.assertIn("status local/checks: missing", out)

    def test_changes_role_with_pass_before_last_push_fails(self):
        rc, out = gate_run(pushed(pr41(), "2026-12-03T08:00:00Z"), OK_STATUS)
        self.assertEqual(rc, 1)
        self.assertIn("role AI dev: PASS before last push", out)
        self.assertIn("role UI/UX: PASS before last push", out)
        self.assertNotIn("Security", out)

    def test_pass_only_role_kept_across_fix_push(self):
        # Security and Software dev only ever said PASS: they keep it. AI dev and UI/UX re-pass after the push.
        extra = [timed(900, "AI dev: PASS", "2026-12-03T08:30:00Z"), timed(901, "UI/UX: PASS", "2026-12-03T08:31:00Z")]
        rc, out = gate_run(pushed(pr41(extra), "2026-12-03T08:00:00Z"), OK_STATUS)
        self.assertEqual(rc, 0, out)

    def test_status_not_success_exits_one(self):
        rc, out = gate_run(pr41(), [{"id": 1, "context": "local/checks", "state": "failure"}])
        self.assertEqual(rc, 1)
        self.assertIn("status local/checks: failure", out)

    def test_newest_status_wins(self):
        old_fail = {"id": 1, "context": "local/checks", "state": "failure"}
        new_ok = {"id": 2, "context": "local/checks", "state": "success"}
        rc, _ = gate_run(pr41(), [new_ok, old_fail])
        self.assertEqual(rc, 0)

    def test_round_cap_line(self):
        extra = [comment(900 + i, "Security: CHANGES\nCause: process\nB: a.rs:1 x") for i in range(3)]
        rc, out = gate_run(pr41(extra), OK_STATUS)
        self.assertEqual(rc, 1)
        self.assertIn("role Security: round cap: orchestrator decides", out)

    def test_json_output(self):
        rc, out = gate_run(
            pr41(),
            [],
            argv=("41", "--repo", "khmoiz/loopview", "--rules", "r.toml", "--require-status", "local/checks", "--json"),
        )
        data = json.loads(out)
        self.assertEqual(rc, 1)
        self.assertFalse(data["pass"])
        self.assertEqual(data["unmet"], ["status local/checks: missing"])

    def test_bad_pr_number_is_rejected(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            gate.main(["4x", "--repo", "khmoiz/loopview", "--rules", "r.toml"])

    def test_api_error_exits_one(self):
        with (
            mock.patch.object(gate.pr_report, "fetch", side_effect=pr_report.GhError("boom")),
            mock.patch.object(gate.os.path, "isfile", return_value=True),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(gate.main(["41", "--repo", "khmoiz/loopview", "--rules", "r.toml"]), 1)


class PureTests(SandboxTestCase):
    def test_check_key(self):
        self.assertEqual(gate.check_key("gate / review-gate"), "review-gate")
        self.assertEqual(gate.check_key("check (ubuntu-latest)"), "check (ubuntu-latest)")

    def test_role_match_is_exact(self):
        plan = {"reviewers": ["Security"], "models": {"Security": "opus"}}
        roles = [{"role": "Not Security", "verdict": "PASS"}]
        rows = pr_report.required_rows(plan, roles)
        self.assertEqual(rows[0]["status"], "missing")
        self.assertEqual(pr_report.required_rows(plan, [{"role": "security", "verdict": "PASS"}])[0]["status"], "PASS")

    def test_latest_states(self):
        s = [{"id": 1, "context": "a", "state": "pending"}, {"id": 3, "context": "a", "state": "success"}]
        self.assertEqual(gate.latest_states(s), {"a": "success"})


class LevelRiseTests(SandboxTestCase):
    def commits(self):
        return [
            {"sha": "a", "commit": {"committer": {"date": "2026-12-03T08:00:00Z"}}},
            {"sha": "b", "commit": {"committer": {"date": "2026-12-03T09:00:00Z"}}},
        ]

    def summary(self):
        return {"roles": [{"role": "Security", "verdict": "PASS", "stale": False, "at": "2026-12-03T08:30:00Z"}]}

    def test_push_after_pass_that_raises_level_expires_it(self):
        s = self.summary()
        gate.mark_level_rise(s, self.commits(), {"a": ["README.md"], "b": ["src/actions.rs"]}, RULES)
        self.assertTrue(s["roles"][0]["stale"])

    def test_push_after_pass_at_same_level_keeps_it(self):
        s = self.summary()
        gate.mark_level_rise(s, self.commits(), {"a": ["src/actions.rs"], "b": ["README.md"]}, RULES)
        self.assertFalse(s["roles"][0]["stale"])

    def test_base_merge_after_pass_does_not_expire_it(self):
        s = self.summary()
        merge = {
            "sha": "m",
            "parents": [{"sha": "m-p1"}, {"sha": "m-p2"}],
            "commit": {"message": "Merge branch 'main' into fix/x", "committer": {"date": "2026-12-03T10:00:00Z"}},
        }
        gate.mark_level_rise(
            s, self.commits() + [merge], {"a": ["README.md"], "b": ["README.md"], "m": ["src/actions.rs"]}, RULES, {"m"}
        )
        self.assertFalse(s["roles"][0]["stale"])

    def test_hand_merge_changing_pr_code_after_pass_expires_it(self):
        s = self.summary()
        merge = {
            "sha": "m",
            "parents": [{"sha": "m-p1"}, {"sha": "m-p2"}],
            "commit": {"message": "resolve", "committer": {"date": "2026-12-03T10:00:00Z"}},
        }
        gate.mark_level_rise(
            s, self.commits() + [merge], {"a": ["README.md"], "b": ["README.md"], "m": ["src/actions.rs"]}, RULES, set()
        )
        self.assertTrue(s["roles"][0]["stale"])


class VerdictRecordTests(SandboxTestCase):
    def setUp(self):
        super().setUp()
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "state", "verdicts.jsonl")
        # the backfill reads PR #125's merge time; PRs in these tests merge before or after it
        cutoff = mock.patch.object(
            gate.pr_report, "gh_api", return_value=json.dumps({"merged_at": "2026-12-07T13:58:14Z"})
        )
        cutoff.start()
        self.addCleanup(cutoff.stop)

    def tearDown(self):
        for root, dirs, files in os.walk(self.dir, topdown=False):
            for name in files:
                os.unlink(os.path.join(root, name))
            for name in dirs:
                os.rmdir(os.path.join(root, name))
        os.rmdir(self.dir)

    def test_gate_run_appends_one_valid_record(self):
        rc, out = gate_run(pr41(), OK_STATUS, verdicts=self.path)
        self.assertEqual(rc, 0, out)
        with open(self.path, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        self.assertEqual(len(lines), 1)
        rec = json.loads(lines[0])
        self.assertEqual(rec["repo"], "khmoiz/loopview")
        self.assertEqual(rec["pr"], 41)
        self.assertEqual(rec["head"], load("pr41_meta.json")["head"]["sha"])
        self.assertEqual(rec["roles"]["Security"], "PASS")
        self.assertEqual(set(rec["roles"]), set(ROLES))
        self.assertIsInstance(rec["round"], dict)
        self.assertTrue(rec["time"].endswith("Z") or "+00:00" in rec["time"])

    def test_record_marks_changes_role(self):
        extra = [comment(900, "Security: CHANGES\nB: a.rs:1 bad name.")]
        gate_run(pr41(extra), OK_STATUS, verdicts=self.path)
        with open(self.path, encoding="utf-8") as fh:
            rec = json.loads(fh.read().splitlines()[0])
        self.assertEqual(rec["roles"]["Security"], "CHANGES")
        self.assertEqual(rec["round"]["security"], 2)  # fixture PASS + this CHANGES

    def test_changes_then_pass_is_not_first_pass(self):
        extra = [comment(900, "Security: CHANGES\nB: a.rs:1 bad name."), comment(901, "Security: PASS")]
        gate_run(pr41(extra), OK_STATUS, verdicts=self.path)
        with open(self.path, encoding="utf-8") as fh:
            rec = json.loads(fh.read().splitlines()[0])
        self.assertIs(rec["first_pass"], False)
        self.assertEqual(rec["roles"]["Security"], "PASS")

    def test_pass_only_is_first_pass(self):
        data = pr41()
        data["comments"] = [c for c in data["comments"] if "CHANGES" not in c["body"]]  # the fixture has CHANGES rounds
        gate_run(data, OK_STATUS, verdicts=self.path)
        with open(self.path, encoding="utf-8") as fh:
            rec = json.loads(fh.read().splitlines()[0])
        self.assertIs(rec["first_pass"], True)

    def test_no_verdict_is_null_first_pass(self):
        data = pr41()
        data["comments"] = []  # no comment at all, so no verdict line
        gate_run(data, OK_STATUS, verdicts=self.path)
        with open(self.path, encoding="utf-8") as fh:
            rec = json.loads(fh.read().splitlines()[0])
        self.assertIsNone(rec["first_pass"])

    def test_fixes_pr_line_is_written(self):
        data = pr41()
        data["meta"]["body"] = "## Why\n\nFixes-PR: #113\n"
        gate_run(data, OK_STATUS, verdicts=self.path)
        with open(self.path, encoding="utf-8") as fh:
            rec = json.loads(fh.read().splitlines()[0])
        self.assertEqual(rec["fixes_pr"], 113)

    def test_no_fixes_pr_line_is_null(self):
        data = pr41()
        data["meta"]["body"] = "## Why\n\nNo bug fix here.\n"
        gate_run(data, OK_STATUS, verdicts=self.path)
        with open(self.path, encoding="utf-8") as fh:
            rec = json.loads(fh.read().splitlines()[0])
        self.assertIsNone(rec["fixes_pr"])

    def test_failed_write_warns_and_gate_still_passes(self):
        blocker = os.path.join(self.dir, "not-a-dir")
        with open(blocker, "w", encoding="utf-8") as fh:
            fh.write("x")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc, out = gate_run(pr41(), OK_STATUS, verdicts=os.path.join(blocker, "v.jsonl"))
        self.assertEqual(rc, 0, out)
        self.assertIn("review gate: pass", out)
        self.assertEqual(err.getvalue().count("warning: verdict record not written"), 1)

    def test_backfill_counts_first_pass(self):
        prs = [
            {"number": 1, "merged_at": "2026-01-01T00:00:00Z", "head": {"sha": "a" * 40}},
            {"number": 2, "merged_at": "2026-01-02T00:00:00Z", "head": {"sha": "b" * 40}},
            {"number": 3, "merged_at": "2026-01-03T00:00:00Z", "head": {"sha": "c" * 40}},
        ]
        comments = {
            1: [comment(1, "Security: PASS")],
            2: [comment(2, "Security: CHANGES\nB: a.rs:1 bad")],
            3: [],
        }

        def fake_list(path, key=None):
            if path.startswith("repos/khmoiz/loopview/pulls?"):
                return prs
            number = int(path.split("/issues/")[1].split("/")[0])
            return comments[number]

        with (
            mock.patch.dict(os.environ, {"FACTORY_VERDICTS": self.path}),
            mock.patch.object(gate.pr_report, "gh_list", side_effect=fake_list),
            contextlib.redirect_stdout(io.StringIO()) as out,
        ):
            self.assertEqual(gate.main(["--backfill", "khmoiz/loopview"]), 0)
        self.assertIn("first pass: 1 of 2 merged PRs with a verdict (1 with no verdict, 3 merged)", out.getvalue())
        with open(self.path, encoding="utf-8") as fh:
            recs = [json.loads(ln) for ln in fh.read().splitlines()]
        self.assertEqual(len(recs), 3)
        by_pr = {r["pr"]: r for r in recs}
        self.assertEqual(by_pr[1]["roles"], {"security": "PASS"})
        self.assertEqual(by_pr[2]["roles"], {"security": "CHANGES"})
        self.assertEqual({pr: r["first_pass"] for pr, r in by_pr.items()}, {1: True, 2: False, 3: None})

    def test_backfill_fills_fixes_pr_from_body(self):
        prs = [
            {"number": 132, "merged_at": "2026-12-08T00:00:00Z", "head": {"sha": "a" * 40}, "body": "Fixes-PR: #113"}
        ]
        old = {
            "repo": "khmoiz/loopview",
            "pr": 132,
            "head": "a" * 40,
            "round": {"Security": 1},
            "roles": {"Security": "PASS"},
            "first_pass": True,
            "first_reject_cause": None,
            "model_served": {},
            "time": "2026-01-01T00:00:00Z",
        }
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(old, sort_keys=True) + "\n")

        def fake_list(path, key=None):
            if path.startswith("repos/khmoiz/loopview/pulls?"):
                return prs
            return [comment(1, "Security: PASS")]

        with (
            mock.patch.dict(os.environ, {"FACTORY_VERDICTS": self.path}),
            mock.patch.object(gate.pr_report, "gh_list", side_effect=fake_list),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(gate.main(["--backfill", "khmoiz/loopview"]), 0)
        with open(self.path, encoding="utf-8") as fh:
            recs = [json.loads(ln) for ln in fh.read().splitlines()]
        self.assertEqual(recs[0]["fixes_pr"], 113)

    def test_backfill_leaves_fixes_pr_absent_before_125(self):
        prs = [
            {"number": 1, "merged_at": "2026-12-07T13:00:00Z", "head": {"sha": "a" * 40}, "body": "Fixes-PR: #113"},
            {"number": 2, "merged_at": "2026-12-07T14:00:00Z", "head": {"sha": "b" * 40}},
        ]
        old = {"repo": "khmoiz/loopview", "pr": 1, "head": "a" * 40, "roles": {}, "fixes_pr": None, "time": "x"}
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(old, sort_keys=True) + "\n")

        def fake_list(path, key=None):
            if path.startswith("repos/khmoiz/loopview/pulls?"):
                return prs
            return [comment(1, "Security: PASS")]

        with (
            mock.patch.dict(os.environ, {"FACTORY_VERDICTS": self.path}),
            mock.patch.object(gate.pr_report, "gh_list", side_effect=fake_list),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(gate.main(["--backfill", "khmoiz/loopview"]), 0)
        with open(self.path, encoding="utf-8") as fh:
            by_pr = {r["pr"]: r for r in (json.loads(ln) for ln in fh.read().splitlines())}
        self.assertNotIn("fixes_pr", by_pr[1])  # merged before #125: unknown, so the field is absent
        self.assertIsNone(by_pr[2]["fixes_pr"])  # merged after #125 with no line: null means no escape

    def _backfill_pre_cutoff_pr(self, cutoff_fn):
        prs = [{"number": 1, "merged_at": "2026-12-07T13:00:00Z", "head": {"sha": "a" * 40}, "body": "Fixes-PR: #113"}]

        def fake_api(path, method=None, body=None):
            if path == "repos/khmoiz/software-factory/pulls/125":
                return cutoff_fn()
            return json.dumps({"merged_at": "2026-01-01T00:00:00Z"})  # loopview's own #125 is older

        def fake_list(path, key=None):
            return prs if path.startswith("repos/khmoiz/loopview/pulls?") else [comment(1, "Security: PASS")]

        with (
            mock.patch.dict(os.environ, {"FACTORY_VERDICTS": self.path}),
            mock.patch.object(gate.pr_report, "gh_api", side_effect=fake_api),
            mock.patch.object(gate.pr_report, "gh_list", side_effect=fake_list),
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            rc = gate.main(["--backfill", "khmoiz/loopview"])
        with open(self.path, encoding="utf-8") as fh:
            return rc, json.loads(fh.read().splitlines()[0])

    def test_backfill_cutoff_is_software_factory_125_not_own_125(self):
        rc, rec = self._backfill_pre_cutoff_pr(lambda: json.dumps({"merged_at": "2026-12-07T13:58:14Z"}))
        self.assertEqual(rc, 0)
        self.assertNotIn("fixes_pr", rec)  # merged before software-factory #125: unknown

    def test_backfill_failed_cutoff_lookup_writes_no_field_and_finishes(self):
        def boom():
            raise gate.pr_report.GhError("gh api failed: 404")

        rc, rec = self._backfill_pre_cutoff_pr(boom)
        self.assertEqual(rc, 0)
        self.assertNotIn("fixes_pr", rec)

    def test_backfill_replaces_old_record_without_first_pass(self):
        prs = [
            {"number": 1, "merged_at": "2026-01-01T00:00:00Z", "head": {"sha": "a" * 40}},
            {"number": 2, "merged_at": "2026-01-02T00:00:00Z", "head": {"sha": "b" * 40}},
        ]
        comments = {
            1: [comment(1, "Security: PASS")],
            2: [comment(2, "Security: CHANGES\nB: a.rs:1 bad")],
        }
        old = {
            "repo": "khmoiz/loopview",
            "pr": 1,
            "head": "a" * 40,
            "round": {"Security": 1},
            "roles": {"Security": "PASS"},
            "time": "2026-01-01T00:00:00Z",
        }
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(old, sort_keys=True) + "\n")

        def fake_list(path, key=None):
            if path.startswith("repos/khmoiz/loopview/pulls?"):
                return prs
            return comments[int(path.split("/issues/")[1].split("/")[0])]

        with (
            mock.patch.dict(os.environ, {"FACTORY_VERDICTS": self.path}),
            mock.patch.object(gate.pr_report, "gh_list", side_effect=fake_list),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(gate.main(["--backfill", "khmoiz/loopview"]), 0)
        with open(self.path, encoding="utf-8") as fh:
            recs = [json.loads(ln) for ln in fh.read().splitlines()]
        self.assertEqual(sorted(r["pr"] for r in recs), [1, 2])  # no duplicate of PR 1
        by_pr = {r["pr"]: r for r in recs}
        self.assertIs(by_pr[1]["first_pass"], True)
        self.assertIs(by_pr[2]["first_pass"], False)
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["verdicts.jsonl"])  # no temp file left behind


class ConfigAndSchemaTests(SandboxTestCase):
    def setUp(self):
        super().setUp()
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "verdicts.jsonl")
        cutoff = mock.patch.object(
            gate.pr_report, "gh_api", return_value=json.dumps({"merged_at": "2026-12-07T13:58:14Z"})
        )
        cutoff.start()
        self.addCleanup(cutoff.stop)

    def tearDown(self):
        for root, dirs, files in os.walk(self.dir, topdown=False):
            for name in files:
                os.unlink(os.path.join(root, name))
            for name in dirs:
                os.rmdir(os.path.join(root, name))
        os.rmdir(self.dir)

    def test_shell_value_is_never_written(self):
        shell = os.path.join(self.dir, "shell.jsonl")
        with mock.patch.dict(os.environ, {"FACTORY_VERDICTS": shell}):
            gate_run(pr41(), OK_STATUS)
        self.assertFalse(os.path.exists(shell))

    def test_tilde_in_verdict_path_expands(self):
        home = os.path.join(self.dir, "home")
        os.mkdir(home)
        cwd = os.getcwd()
        os.chdir(self.dir)
        try:
            with mock.patch.dict(os.environ, {"HOME": home}):
                gate_run(pr41(), OK_STATUS, verdicts="~/state/v.jsonl")
        finally:
            os.chdir(cwd)
        self.assertTrue(os.path.isfile(os.path.join(home, "state", "v.jsonl")))
        self.assertFalse(os.path.exists(os.path.join(self.dir, "~")))

    def test_backfill_limit_takes_newest(self):
        prs = [
            {"number": 1, "merged_at": "2026-01-01T00:00:00Z", "head": {"sha": "a" * 40}},
            {"number": 2, "merged_at": "2026-01-02T00:00:00Z", "head": {"sha": "b" * 40}},
            {"number": 3, "merged_at": "2026-01-03T00:00:00Z", "head": {"sha": "c" * 40}},
        ]
        comments = {
            1: [comment(1, "Security: CHANGES\nB: a.rs:1 bad")],
            2: [comment(2, "Security: CHANGES\nB: a.rs:1 bad")],
            3: [],
        }

        def fake_list(path, key=None):
            if path.startswith("repos/khmoiz/loopview/pulls?"):
                return prs
            return comments[int(path.split("/issues/")[1].split("/")[0])]

        with (
            mock.patch.dict(os.environ, {"FACTORY_VERDICTS": self.path}),
            mock.patch.object(gate.pr_report, "gh_list", side_effect=fake_list),
            contextlib.redirect_stdout(io.StringIO()) as out,
        ):
            self.assertEqual(gate.main(["--backfill", "khmoiz/loopview", "--limit", "2"]), 0)
        self.assertIn("first pass: 0 of 1 merged PRs with a verdict (1 with no verdict, 2 merged)", out.getvalue())
        with open(self.path, encoding="utf-8") as fh:
            self.assertEqual(sorted(json.loads(ln)["pr"] for ln in fh.read().splitlines()), [2, 3])

    def test_one_shared_verdict_parser(self):
        self.assertFalse(hasattr(gate, "verdict_of"))
        self.assertEqual(gate.pr_report.verdict_line("\n  Security: CHANGES\nB: x.rs:1 bad"), ("security", "CHANGES"))
        self.assertIsNone(gate.pr_report.verdict_line("hello\nSecurity: PASS"))

    def test_written_record_matches_schema(self):
        with open(SCHEMA, encoding="utf-8") as fh:
            schema = json.load(fh)
        gate_run(pr41([comment(900, "Security: CHANGES\nB: a.rs:1 bad")]), OK_STATUS, verdicts=self.path)
        with open(self.path, encoding="utf-8") as fh:
            rec = json.loads(fh.read().splitlines()[0])
        self.assertEqual(schema_errors(rec, schema), [])
        self.assertNotEqual(schema_errors({"repo": "nope"}, schema), [])  # the checker does catch a bad record


class RolesOnlyTests(SandboxTestCase):
    def test_roles_only_ignores_failed_check_and_missing_status(self):
        rc, out = gate_run(
            pr41(extra_checks=[check(999, "lint", conclusion="failure")]),
            [],
            argv=("41", "--repo", "khmoiz/loopview", "--rules", "r.toml", "--roles-only", "--json"),
        )
        data = json.loads(out)
        self.assertEqual(rc, 0, out)
        self.assertTrue(data["pass"])
        self.assertEqual(data["unmet"], [])

    def test_roles_only_still_fails_on_changes(self):
        extra = [comment(900, "Security: CHANGES\nCause: process\nB: a.rs:1 bad")]
        rc, out = gate_run(
            pr41(extra), [], argv=("41", "--repo", "khmoiz/loopview", "--rules", "r.toml", "--roles-only")
        )
        self.assertEqual(rc, 1)
        self.assertIn("role Security: CHANGES", out)
        self.assertNotIn("status", out)


PAIR_PLAN = dict(PLAN, reviewers=["Ticket alignment"], models={"Ticket alignment": "opus"})


def paired_verdict(pr, repo_other):
    return comment(
        950 + pr,
        f"Ticket alignment: PASS\nHead: push\nF: Same ticket as the other half in {repo_other}. Both halves checked.",
    )


class PairedVerdictTests(SandboxTestCase):
    """#116 item 3: one reviewer posts one alignment verdict on each half of a paired change. Guards on main."""

    def gate(self, pr, repo, comments):
        data = pr41()
        data["comments"] = comments
        argv = (str(pr), "--repo", repo, "--rules", "r.toml", "--roles-only")
        return gate_run(data, [], argv=argv, plan=PAIR_PLAN)

    def test_paired_verdict_passes_on_each_half(self):
        rc_a, out_a = self.gate(41, "khmoiz/loopview", [paired_verdict(41, "khmoiz/gate-b#42")])
        rc_b, out_b = self.gate(42, "khmoiz/gate-b", [paired_verdict(42, "khmoiz/loopview#41")])
        self.assertEqual(rc_a, 0, out_a)
        self.assertEqual(rc_b, 0, out_b)

    def test_verdict_on_a_alone_does_not_satisfy_b(self):
        rc, out = self.gate(42, "khmoiz/gate-b", [])
        self.assertEqual(rc, 1)
        self.assertIn("role Ticket alignment: missing", out)


class UnmetTests(SandboxTestCase):
    def summary(self, status="missing", checks=()):
        return {
            "required": [{"role": "AI dev", "status": status}],
            "roles": [],
            "checks": list(checks),
            "override": None,
        }

    def test_missing_role_names_the_comment_to_post(self):
        self.assertEqual(
            gate.unmet(self.summary(), {}, []),
            ['role AI dev: missing (post a comment line "AI dev: PASS" or "AI dev: CHANGES")'],
        )

    def test_pending_check_prints_running(self):
        checks = [{"name": "ci / build", "state": "pending", "link": ""}]
        self.assertEqual(gate.unmet(self.summary("PASS", checks), {}, []), ["check ci / build: running"])

    def test_roles_only_skips_checks_and_statuses(self):
        checks = [{"name": "ci / build", "state": "failure", "link": ""}]
        lines = gate.unmet(self.summary("PASS", checks), {}, ["local/checks"], roles_only=True)
        self.assertEqual(lines, [])


def size_data(files=(), commits=(), body="Closes #212", base_merges=()):
    return {
        "meta": {"body": body},
        "files": list(files),
        "commits": list(commits),
        "base_merges": set(base_merges),
    }


def sized(name, lines):
    return {"filename": name, "additions": lines, "deletions": 0}


def sized_commit(n, ticket=212, parents=1):
    return {
        "sha": f"c{n}",
        "parents": [{"sha": "p"}] * parents,
        "commit": {"message": f"feat(gate): step {n} (#{ticket})"},
    }


SIZE_RULES = {"size": {"content": ["resources/**"]}}


class SizeLimitTests(SandboxTestCase):
    def test_3501_code_lines_fail_and_3500_pass(self):
        self.assertEqual(gate.size_unmet(size_data([sized("src/a.py", 3500)]), SIZE_RULES), [])
        lines = gate.size_unmet(size_data([sized("src/a.py", 3501)]), SIZE_RULES)
        self.assertEqual(len(lines), 1)
        self.assertIn("3501 changed lines of code, limit 3500: split the ticket", lines[0])

    def test_lock_and_content_lines_do_not_count(self):
        files = [sized("src/a.py", 3500), sized("Cargo.lock", 900), sized("web/package-lock.json", 900)]
        self.assertEqual(gate.size_unmet(size_data(files), SIZE_RULES), [])
        content = gate.size_unmet(size_data([sized("resources/a.md", 900)]), SIZE_RULES)
        self.assertEqual(content, [])

    def test_31_commits_fail_and_30_pass(self):
        self.assertEqual(gate.size_unmet(size_data(commits=[sized_commit(i) for i in range(30)]), SIZE_RULES), [])
        lines = gate.size_unmet(size_data(commits=[sized_commit(i) for i in range(31)]), SIZE_RULES)
        self.assertEqual(len(lines), 1)
        self.assertIn("31 commits, limit 30: squash the commits or split the ticket", lines[0])

    def test_merge_of_another_branch_fails_and_base_merge_passes(self):
        merge = sized_commit(1, parents=2)
        lines = gate.size_unmet(size_data(commits=[merge]), SIZE_RULES)
        self.assertEqual(len(lines), 1)
        self.assertIn("merge commit", lines[0])
        self.assertEqual(gate.size_unmet(size_data(commits=[merge], base_merges=["c1"]), SIZE_RULES), [])

    def test_commits_for_two_tickets_fail(self):
        commits = [sized_commit(1, 212), sized_commit(2, 213)]
        lines = gate.size_unmet(size_data(commits=commits), SIZE_RULES)
        self.assertEqual(len(lines), 1)
        self.assertIn("2 tickets (#212, #213), limit 1: split the PR", lines[0])

    def test_code_and_content_together_fail(self):
        files = [sized("src/a.py", 5), sized("resources/a.md", 5)]
        lines = gate.size_unmet(size_data(files), SIZE_RULES)
        self.assertEqual(len(lines), 1)
        self.assertIn("both code and content", lines[0])
        self.assertEqual(gate.size_unmet(size_data(files[:1]), SIZE_RULES), [])

    def test_limits_come_from_the_size_table(self):
        rules = {"size": {"code_lines": 10, "commits": 1}}
        files, commits = [sized("src/a.py", 11)], [sized_commit(1), sized_commit(2)]
        self.assertEqual(len(gate.size_unmet(size_data(files, commits), rules)), 2)

    def test_gate_prints_the_size_line_and_fails(self):
        rc, out = gate_run(pr41(), OK_STATUS, size=["size: 3501 changed lines of code, limit 3500: split the ticket"])
        self.assertEqual(rc, 1)
        self.assertIn("limit 3500: split the ticket", out)

    def test_override_does_not_skip_the_size_check(self):
        extra = [comment(900, "Orchestrator: gate override accepted risk")]
        rc, out = gate_run(pr41(extra), OK_STATUS, size=["size: 31 commits, limit 30: squash the commits"])
        self.assertEqual(rc, 1)
        self.assertIn("limit 30: squash the commits", out)


def small_rules_file(test):
    """Real rules (fixture) plus the [small_diff] table; removed after the test."""
    fd, path = tempfile.mkstemp(suffix=".toml")
    with (
        os.fdopen(fd, "w", encoding="utf-8") as fh,
        open(os.path.join(HERE, "fixtures", "review-rules.toml"), encoding="utf-8") as src,
    ):
        fh.write(src.read() + "\n[small_diff]\n")
    test.addCleanup(os.unlink, path)
    return path


def file_item(lines):
    return {
        "filename": ".github/workflows/ci.yml",
        "additions": lines // 2,
        "deletions": lines - lines // 2,
        "status": "modified",
    }


class SmallDiffGateTests(SandboxTestCase):
    """The gate applies small_diff: real triage, only the fetch and API calls are mocked."""

    def gate_small(self, lines, verdicts):
        data = pr41()
        data["files"] = [file_item(lines)]
        data["comments"] = [comment(900 + i, f"{role}: PASS\nF: ok") for i, role in enumerate(verdicts)]
        rules = small_rules_file(self)
        out = io.StringIO()
        with (
            mock.patch.dict(os.environ, {"FACTORY_VERDICTS": DEFAULT_VERDICTS}),
            mock.patch.object(gate.pr_report, "fetch", return_value=data),
            mock.patch.object(gate.pr_report, "gh_list", return_value=OK_STATUS),
            mock.patch.object(gate.pr_report, "gh_api", return_value='{"files": []}'),
            contextlib.redirect_stdout(out),
        ):
            rc = gate.main(["41", "--repo", "khmoiz/loopview", "--rules", rules, "--require-status", "local/checks"])
        return rc, out.getvalue()

    def test_two_line_s4_pr_with_two_passes_passes(self):
        rc, out = self.gate_small(2, ["Security", "Ticket alignment"])
        self.assertEqual(rc, 0, out)
        self.assertIn("review gate: pass", out)

    def test_eleven_line_s4_pr_needs_full_roles(self):
        rc, out = self.gate_small(11, ["Security", "Ticket alignment"])
        self.assertEqual(rc, 1)
        self.assertIn("role software dev: missing", out)
        self.assertIn("role AI dev: missing", out)


class BaseMergePassTests(SandboxTestCase):
    """A base-branch merge after a PASS keeps it only when the PR diff patch-id and CI are unchanged."""

    OLD, MERGE, NEW = "1" * 40, "2" * 40, "3" * 40

    def setUp(self):
        super().setUp()
        self.path = os.path.join(self.sandbox, "verdicts.jsonl")
        self.diffs = synthetic_diffs(self.sandbox)

    def data(self, commits, head, checks, reviewed: "str | None" = OLD):
        data = pr41()
        data["comments"] = [timed(900, "Security: CHANGES\nB: a.rs:1 bad", "2026-12-03T07:00:00Z")]
        body = "Security: PASS" + (f"\nHead: {reviewed}" if reviewed else "")
        data["comments"] += [timed(901, body, "2026-12-03T08:00:00Z")]
        data["comments"] += [
            timed(910 + i, f"{r}: PASS", "2026-12-03T08:00:00Z") for i, r in enumerate(ROLES) if r != "Security"
        ]
        data["commits"], data["base_merges"], data["checks"] = commits, set(), checks
        data["meta"]["head"]["sha"] = head
        return data

    def commit(self, sha, when, parents):
        return {
            "sha": sha,
            "parents": [{"sha": "p"}] * parents,
            "commit": {"message": "fix(gate): push", "committer": {"date": when}},
        }

    def run_pass(self, commits, head, checks, diff, reviewed: "str | None" = OLD, diffs=None):
        """One gate run at `head` with an empty verdict file: the Head-line diff is fetched live. Check suites
        follow the committer dates only so the same tests also run against the old timing gate (b7abf90)."""
        times = {c["sha"]: c["commit"]["committer"]["date"] for c in commits}
        diffs = {self.OLD: self.diffs["pass"], head: diff} | (diffs or {})
        data = self.data(commits, head, checks, reviewed)
        return gate_run(data, OK_STATUS, verdicts=self.path, diff=diffs, pushed=times)

    def test_head_line_and_clean_base_merge_keeps(self):
        commits = [
            self.commit(self.OLD, "2026-12-03T08:30:00Z", 1),  # a date after the PASS: timing cannot place it
            self.commit(self.MERGE, "2026-12-03T09:00:00Z", 2),
        ]
        rc, out = self.run_pass(commits, self.MERGE, [check(2, "lint")], self.diffs["merge"])
        self.assertEqual(rc, 0, out)
        self.assertIn(f"kept PASS security: PR #41 {self.OLD} -> {self.MERGE}", out)

    def test_head_line_not_on_line_two_stays_stale(self):
        data = self.data(self.merge_commits(), self.MERGE, [check(2, "lint")], reviewed=None)
        data["comments"][1]["body"] = f"Security: PASS\nChecked: a run.\nModel: m\nHead: {self.OLD}"
        diffs = {self.OLD: self.diffs["pass"], self.MERGE: self.diffs["merge"]}
        rc, out = gate_run(data, OK_STATUS, verdicts=self.path, diff=diffs)
        self.assertEqual(rc, 1, out)
        self.assertNotIn("kept PASS", out)

    def test_no_head_line_stays_stale(self):
        rc, out = self.run_pass(
            self.merge_commits(), self.MERGE, [check(2, "lint")], self.diffs["merge"], reviewed=None
        )
        self.assertEqual(rc, 1, out)
        self.assertIn("role Security: PASS before last push", out)
        self.assertNotIn("kept PASS", out)

    def test_head_sha_not_in_pr_stays_stale(self):
        rc, out = self.run_pass(
            self.merge_commits(), self.MERGE, [check(2, "lint")], self.diffs["merge"], reviewed="9" * 40
        )
        self.assertEqual(rc, 1, out)
        self.assertNotIn("kept PASS", out)

    def test_non_merge_commit_after_head_stays_stale(self):
        side = "5" * 40  # a code commit after the reviewed head, then a base merge
        commits = [
            self.commit(self.OLD, "2026-12-03T07:30:00Z", 1),
            self.commit(side, "2026-12-03T07:40:00Z", 1),
            self.commit(self.MERGE, "2026-12-03T09:00:00Z", 2),
        ]
        rc, out = self.run_pass(
            commits, self.MERGE, [check(2, "lint")], self.diffs["merge"], diffs={side: self.diffs["pass"]}
        )
        self.assertEqual(rc, 1, out)
        self.assertNotIn("kept PASS", out)

    def test_empty_verdict_file_still_keeps_pass(self):
        open(self.path, "w").close()
        rc, out = self.run_pass(self.merge_commits(), self.MERGE, [check(2, "lint")], self.diffs["merge"])
        self.assertEqual(rc, 0, out)
        self.assertIn(f"kept PASS security: PR #41 {self.OLD} -> {self.MERGE}", out)

    def test_later_merge_that_changes_a_line_stays_stale(self):
        commits = self.merge_commits()
        rc, out = self.run_pass(commits, self.MERGE, [check(2, "lint")], self.diffs["change"])
        self.assertEqual(rc, 1, out)
        self.assertIn("role Security: PASS before last push", out)
        self.assertNotIn("kept PASS", out)

    def merge_commits(self):
        return [
            self.commit(self.OLD, "2026-12-03T07:30:00Z", 1),
            self.commit(self.MERGE, "2026-12-03T09:00:00Z", 2),
        ]

    def test_base_merge_same_patch_and_green_ci_passes_and_logs(self):
        rc, out = self.run_pass(self.merge_commits(), self.MERGE, [check(2, "lint")], self.diffs["merge"])
        self.assertEqual(rc, 0, out)
        self.assertIn(f"kept PASS security: PR #41 {self.OLD} -> {self.MERGE} patch-id {self.diffs['pass_id']}", out)
        with open(self.path, encoding="utf-8") as fh:
            self.assertEqual(json.loads(fh.read().splitlines()[-1])["patch_id"], self.diffs["pass_id"])

    def test_base_merge_red_ci_fails(self):
        rc, out = self.run_pass(
            self.merge_commits(), self.MERGE, [check(2, "lint", conclusion="failure")], self.diffs["merge"]
        )
        self.assertEqual(rc, 1, out)
        self.assertIn("check lint: failure", out)
        self.assertIn("role Security: PASS before last push", out)

    def test_base_merge_missing_ci_fails(self):
        rc, out = self.run_pass(self.merge_commits(), self.MERGE, [], self.diffs["merge"])
        self.assertEqual(rc, 1, out)
        self.assertIn("role Security: PASS before last push", out)

    def test_base_merge_changing_only_indentation_fails(self):
        commits = self.merge_commits() + [self.commit(self.NEW, "2026-12-03T09:30:00Z", 2)]
        rc, out = self.run_pass(commits, self.NEW, [check(2, "lint")], self.diffs["indent"])
        self.assertEqual(rc, 1, out)
        self.assertIn("role Security: PASS before last push", out)
        self.assertNotIn("kept PASS", out)

    def test_one_line_code_change_fails(self):
        commits = self.merge_commits() + [self.commit(self.NEW, "2026-12-03T09:30:00Z", 1)]
        rc, out = self.run_pass(commits, self.NEW, [check(2, "lint")], self.diffs["change"])
        self.assertEqual(rc, 1, out)
        self.assertIn("role Security: PASS before last push", out)
        self.assertNotIn("kept PASS", out)


def synthetic_diffs(folder):
    """Real git diffs (base...head) of a tiny repo: the PASS state, the same PR after a base merge, and one more line."""
    repo = os.path.join(folder, "repo")
    os.makedirs(repo)

    def git(*args, text=True):
        proc = subprocess.run(
            ["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@example.test", *args],
            capture_output=True,
            text=text,
            check=True,
        )
        return proc.stdout

    def write(name, body):
        with open(os.path.join(repo, name), "w", encoding="utf-8") as fh:
            fh.write(body)
        git("add", name)
        git("commit", "-q", "-m", name)

    git("init", "-q", "-b", "main")
    write("a.txt", "one\ntwo\nthree\n")
    git("switch", "-q", "-c", "pr")
    write("a.txt", "one\nTWO\nthree\n")
    diffs = {"pass": git("diff", "main...pr")}
    git("switch", "-q", "main")
    write("b.txt", "base\n")
    git("switch", "-q", "-c", "indent", "pr")
    git("merge", "-q", "--no-commit", "main")
    write_unstaged = os.path.join(repo, "a.txt")
    with open(write_unstaged, "w", encoding="utf-8") as fh:
        fh.write("one\n  TWO\nthree\n")
    git("add", "a.txt")
    git("commit", "-q", "-m", "merge main, re-indent a.txt")
    diffs["indent"] = git("diff", "main...indent")
    git("switch", "-q", "pr")
    git("merge", "-q", "--no-edit", "main")
    diffs["merge"] = git("diff", "main...pr")
    write("a.txt", "one\nTWO\nthree\nfour\n")
    diffs["change"] = git("diff", "main...pr")
    diffs["pass_id"] = patch_id(diffs["pass"])
    return diffs


def patch_id(diff):
    return gate.patch_key(diff)


class PatchKeyTests(unittest.TestCase):
    """Same change after a base merge (new index lines, moved hunks, other context) keeps its key; an indent change does not."""

    BASE = "diff --git a/a.txt b/a.txt\nindex 1111111..2222222 100644\n--- a/a.txt\n+++ b/a.txt\n@@ -1,3 +1,3 @@\n one\n-two\n+TWO\n three\n"

    def test_index_offset_and_context_do_not_change_key(self):
        moved = "diff --git a/a.txt b/a.txt\nindex 3333333..4444444 100644\n--- a/a.txt\n+++ b/a.txt\n@@ -10,4 +12,4 @@ x\n zero\n one\n-two\n+TWO\n three\n"
        self.assertEqual(patch_id(self.BASE), patch_id(moved))

    def test_indent_change_changes_key(self):
        indent = self.BASE.replace("+TWO", "+  TWO")
        self.assertNotEqual(patch_id(self.BASE), patch_id(indent))

    def test_mode_change_changes_key(self):
        head = "diff --git a/x.sh b/x.sh\nold mode 100644\nnew mode 100755\n"
        self.assertNotEqual(patch_id(head), patch_id(head.replace("100755", "100600")))

    def test_rename_changes_key(self):
        rename = "diff --git a/a.txt b/b.txt\nsimilarity index 90%\nrename from a.txt\nrename to b.txt\n"
        self.assertNotEqual(patch_id(rename), patch_id(rename.replace("90%", "60%")))

    def test_binary_edit_changes_key(self):
        binary = "diff --git a/i.png b/i.png\nindex 1111111..2222222 100644\nBinary files a/i.png and b/i.png differ\n"
        self.assertNotEqual(patch_id(binary), patch_id(binary.replace("2222222", "3333333")))


class StatusDescTests(unittest.TestCase):
    MISSING = 'role {}: missing (post a comment line "{}: PASS" or "{}: CHANGES")'

    def line(self, role):
        return self.MISSING.format(role, role, role)

    def test_one_missing_role_keeps_old_text(self):
        lines = [self.line("software dev"), self.line("AI dev")]
        self.assertEqual(gate.status_desc(lines[:1]), lines[0])
        self.assertEqual(gate.status_desc(lines[:1] + ["role x: CHANGES"]), lines[0] + " (+1 more in the job log)")

    def test_four_missing_roles_name_all(self):
        roles = ["software dev", "alignment", "AI dev", "security"]
        desc = gate.status_desc([self.line(r) for r in roles])
        self.assertEqual(desc, 'missing: software dev, alignment, AI dev, security (post "<role>: PASS")')
        self.assertLessEqual(len(desc), 140)

    def test_long_list_cut_ends_with_plus_n(self):
        roles = [f"reviewer role number {i}" for i in range(8)]
        desc = gate.status_desc([self.line(r) for r in roles])
        self.assertLessEqual(len(desc), 140)
        self.assertRegex(desc, r" \+\d+ \(post ")
        self.assertIn("reviewer role number 0", desc)
        self.assertNotIn("reviewer role number 7", desc)

    def test_other_unmet_lines_counted(self):
        lines = [self.line("alignment"), self.line("AI dev"), "role security: CHANGES"]
        self.assertEqual(
            gate.status_desc(lines),
            'missing: alignment, AI dev (post "<role>: PASS") +1 more in the job log',
        )


if __name__ == "__main__":
    unittest.main()
