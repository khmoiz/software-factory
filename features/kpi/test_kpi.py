"""Tests for features/kpi/kpi.py with small fixtures (no network). Run: python3 -m unittest discover -s features/kpi -p 'test_*.py'"""

import json
import pathlib
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kpi  # noqa: E402

REJ = {"opened": 4, "rejected": 1, "merged_older_7d": 2, "still_merged_7d": 1}


def rec(pr, rounds=(1,), first_pass=True, cause=None, interventions=None):
    r = {"repo": "o/r", "pr": pr, "round": {f"r{i}": n for i, n in enumerate(rounds)}, "first_pass": first_pass}
    r["first_reject_cause"] = cause
    if interventions is not None:
        r["interventions"] = {"fix": interventions, "override": 0}
    return r


def note(body, at, login="reviewer", association="MEMBER"):
    return {"body": body, "createdAt": at, "user": {"login": login}, "author_association": association}


def pr(number, merged=True, body="", comments=(), commits=()):
    return {
        "number": number,
        "mergedAt": "2026-12-01T00:00:00Z" if merged else None,
        "body": body,
        "comments": list(comments),
        "commits": [{"committedDate": t} for t in commits],
    }


class KpiTests(unittest.TestCase):
    def test_escaped_defects_per_merged_pr(self):
        prs = [pr(1), pr(2), pr(3, body="Fixes-PR: #1"), pr(4, merged=False, body="Fixes-PR: #9")]
        k = kpi.kpis(kpi.row([], prs, REJ))
        self.assertEqual((k["escaped"], k["merged"]), (1, 3))
        self.assertAlmostEqual(k["escaped_defects"], 1 / 3)

    def test_rejection_and_still_merged_come_from_rejections(self):
        k = kpi.kpis(kpi.row([], [], REJ))
        self.assertEqual(k["rejection_rate"], 0.25)
        self.assertEqual(k["still_merged_7d"], 0.5)

    def test_valid_catch_needs_a_later_commit_and_no_override(self):
        fixed = pr(
            1,
            comments=[note("Security: CHANGES\nCause: scope", "2026-12-01T01:00:00Z")],
            commits=["2026-12-01T02:00:00Z"],
        )
        no_commit = pr(
            2, comments=[note("Security: CHANGES", "2026-12-01T01:00:00Z")], commits=["2026-12-01T00:00:00Z"]
        )
        overridden = pr(
            3,
            comments=[
                note("AI dev: CHANGES", "2026-12-01T01:00:00Z"),
                note("Orchestrator: gate override owner said so", "2026-12-01T03:00:00Z"),
            ],
            commits=["2026-12-01T02:00:00Z"],
        )
        bot = pr(4, comments=[note("Security: CHANGES", "2026-12-01T01:00:00Z", login="x[bot]")])
        k = kpi.kpis(kpi.row([], [fixed, no_commit, overridden, bot], REJ))
        self.assertEqual(k["changes_verdicts"], 3)
        self.assertAlmostEqual(k["valid_catch_rate"], 1 / 3)

    def test_rounds_median_and_p90_of_max_round_per_pr(self):
        recs = [
            rec(n, rounds=r) for n, r in enumerate([(1,), (1, 2), (2,), (3, 1), (1,), (1,), (1,), (2,), (1,), (5,)])
        ]
        k = kpi.kpis(kpi.row(recs, [], REJ))
        self.assertEqual(k["rounds_median"], 1.5)
        self.assertEqual(k["rounds_p90"], 3)

    def test_interventions_without_field_are_unknown_not_zero(self):
        recs = [rec(1, interventions=2), rec(2, interventions=0), rec(3)]
        k = kpi.kpis(kpi.row(recs, [], REJ))
        self.assertEqual(k["interventions_count"], 2)
        self.assertEqual(k["interventions_mean"], 1)
        self.assertEqual(k["interventions_unknown_prs"], 1)

    def test_interventions_from_comments_when_record_has_no_field(self):
        lines = [
            note("Orchestrator: intervention fix: x\nOrchestrator: intervention rebase: y", "2026-12-01T01:00:00Z"),
            note("Orchestrator: intervention rebase: z", "2026-12-01T02:00:00Z"),
            note("Orchestrator: intervention fix: w", "2026-12-01T03:00:00Z", association="NONE"),
        ]
        k = kpi.kpis(kpi.row([rec(5), rec(6)], [pr(5, comments=lines)], REJ))
        self.assertEqual((k["interventions_count"], k["interventions_unknown_prs"]), (2, 1))

    def test_valid_catch_ignores_non_member_verdicts_and_overrides(self):
        member = note("Security: CHANGES\nCause: scope", "2026-12-01T01:00:00Z")
        fake_override = note("Orchestrator: gate override trust me", "2026-12-01T03:00:00Z", association="NONE")
        fake_verdict = note("AI dev: CHANGES", "2026-12-01T01:00:00Z", association="CONTRIBUTOR")
        p = pr(1, comments=[member, fake_override, fake_verdict], commits=["2026-12-01T02:00:00Z"])
        self.assertEqual(kpi.valid_catch(p), (1, 1))

    def test_first_pass_with_cause_breakdown(self):
        recs = [
            rec(1),
            rec(2, first_pass=False, cause="scope"),
            rec(3, first_pass=False, cause="scope"),
            rec(4, first_pass=None),
        ]
        k = kpi.kpis(kpi.row(recs, [], REJ))
        self.assertAlmostEqual(k["first_pass_rate"], 1 / 3)
        self.assertEqual(k["first_reject_causes"], {"scope": 2})

    def test_tokens_column_points_to_loopview(self):
        self.assertEqual(kpi.kpis(kpi.row([], [], REJ))["tokens_per_merged_pr"], "see loopview #432")

    def test_total_sums_rows_and_last_record_per_pr_counts(self):
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as fh:
            fh.write(json.dumps(rec(1, rounds=(1,))) + "\n" + json.dumps(rec(1, rounds=(3,))) + "\n")
        recs = kpi.load_records(fh.name)
        self.assertEqual(list(recs.values())[0]["round"], {"r0": 3})
        a = kpi.row([rec(1, interventions=1)], [pr(1)], REJ)
        b = kpi.row(
            [rec(2, rounds=(4,))], [{"number": 2, "mergedAt": "2026-12-01T00:00:00Z", "body": "Fixes-PR: #2"}], REJ
        )
        t = kpi.kpis(kpi.total([a, b]))
        self.assertEqual((t["merged"], t["escaped"], t["opened"]), (2, 1, 8))
        self.assertEqual(t["rounds_p90"], 4)
        self.assertEqual(t["interventions_unknown_prs"], 1)


if __name__ == "__main__":
    unittest.main()
