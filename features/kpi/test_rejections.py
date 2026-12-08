"""Tests for features/kpi/rejections.py with fixture data (no network). Run: python3 -m unittest discover -s features/kpi -p 'test_*.py'"""

import datetime as dt
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import rejections as rj  # noqa: E402

NOW = dt.datetime(2026, 12, 7, tzinfo=dt.timezone.utc)


def days_ago(n):
    return (NOW - dt.timedelta(days=n)).strftime("%Y-%m-%dT%H:%M:%SZ")


def pr(number, state="OPEN", merged=None, created=1, body="", oid=None, assoc="MEMBER"):
    return {
        "number": number,
        "title": f"PR {number}",
        "state": state,
        "body": body,
        "authorAssociation": assoc,
        "createdAt": days_ago(created),
        "mergedAt": days_ago(merged) if merged is not None else None,
        "mergeCommit": {"oid": oid} if oid else None,
    }


class ParseLogTest(unittest.TestCase):
    def test_parses_records(self):
        text = 'abc123\x1fsubject one\x1fbody one\x1e\ndef456\x1fRevert "x"\x1fThis reverts commit abc123.\x1e\n'
        log = rj.parse_log(text)
        self.assertEqual(log[0], ("abc123", "subject one", "body one"))
        self.assertEqual(log[1][0], "def456")


class ComputeTest(unittest.TestCase):
    def test_counts_each_kind_once(self):
        prs = [
            pr(1, state="CLOSED", created=10),  # closed, comment reason
            pr(2, state="CLOSED", created=10),  # closed, no comment -> unknown
            pr(3, state="CLOSED", created=10),  # superseded by 5, reason conflict
            pr(4, merged=9, created=10, oid="aaa1111"),  # merged, reverted by commit bbb222
            pr(5, created=2, body="Supersedes: #3 Reason: conflict"),  # open replacement
            pr(6, merged=20, created=21, oid="ccc333"),  # merged, still merged
            pr(7, merged=1, created=2, body="Fixes-PR: #6\n"),  # merged, not old enough
        ]
        comments = {1: [{"author_association": "OWNER", "body": "Closed: stale work"}], 2: []}
        log = rj.parse_log('bbb222\x1fRevert "PR 4"\x1fThis reverts commit aaa1111.\x1e')
        r = rj.compute(prs, comments, log, NOW)
        self.assertEqual(r["counts"], {"closed": 2, "superseded": 1, "reverted": 1})
        self.assertEqual(r["reasons"], {"closed:stale work": 1, "closed:unknown": 1, "superseded:conflict": 1})
        self.assertEqual(r["opened"], 7)
        self.assertAlmostEqual(r["rejection_rate"], 4 / 7)
        self.assertEqual(r["fix_after_merge"], 1)
        self.assertEqual((r["merged_older_7d"], r["still_merged_7d"]), (2, 1))

    def test_comment_from_non_member_is_ignored(self):
        prs = [pr(1, state="CLOSED", created=3)]
        comments = {1: [{"author_association": "NONE", "body": "Closed: stale"}]}
        r = rj.compute(prs, comments, [], NOW)
        self.assertEqual(r["reasons"], {"closed:unknown": 1})

    def test_since_filters_opened(self):
        prs = [pr(1, state="CLOSED", created=3), pr(2, state="CLOSED", created=40)]
        r = rj.compute(prs, {}, [], NOW, since_days=30)
        self.assertEqual(r["opened"], 1)
        self.assertEqual(r["rejected"], 1)

    def test_no_opened_prs_gives_no_rate(self):
        r = rj.compute([], {}, [], NOW)
        self.assertIsNone(r["rejection_rate"])
        self.assertIsNone(r["survival_7d"])

    def test_revert_title_maps_to_sha_pr(self):
        prs = [pr(9, merged=10, created=11, oid="fff0000")]
        log = rj.parse_log('eee111\x1fRevert "thing"\x1fno sha here\x1e')
        self.assertEqual(rj.compute(prs, {}, log, NOW)["counts"]["reverted"], 0)
        log = rj.parse_log('eee111\x1fRevert "thing"\x1fThis reverts commit fff0000.\x1e')
        self.assertEqual(rj.compute(prs, {}, log, NOW)["counts"]["reverted"], 1)

    def test_squash_revert_title_maps_to_pr_number(self):
        prs = [pr(9, merged=10, created=11, oid="fff0000")]
        log = rj.parse_log('eee1111\x1fRevert "feat: x (#9)"\x1f\x1e')
        self.assertEqual(rj.compute(prs, {}, log, NOW)["counts"]["reverted"], 1)

    def test_supersedes_from_non_member_is_ignored(self):
        prs = [
            pr(3, state="CLOSED", created=10),
            pr(5, created=2, body="Supersedes: #3 Reason: conflict", assoc="NONE"),
        ]
        r = rj.compute(prs, {}, [], NOW)
        self.assertEqual(r["counts"]["superseded"], 0)
        self.assertEqual(r["reasons"], {"closed:unknown": 1})


if __name__ == "__main__":
    unittest.main()
