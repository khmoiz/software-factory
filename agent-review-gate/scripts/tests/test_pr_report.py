"""Tests for agent-review-gate/scripts/pr_report.py. Run: python3 -m unittest discover agent-review-gate/scripts/tests"""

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

import pr_report  # noqa: E402
import triage  # noqa: E402

FIXTURES = os.path.join(HERE, "fixtures")
RULES = triage.load_rules(os.path.join(FIXTURES, "review-rules.toml"))
BLOCKED = "## 🔴 **Worker** fixes 1 blocker below, then "


def load(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as fh:
        return json.load(fh)


def meta(number=1, body="Closes #5", sha="abcdef1234567"):
    return {"number": number, "title": "feat(x): y", "body": body, "base": {"ref": "dev"}, "head": {"sha": sha}}


def comment(cid, body, login="reviewer", kind="User", association="OWNER"):
    return {
        "id": cid,
        "body": body,
        "user": {"login": login, "type": kind},
        "author_association": association,
        "html_url": f"https://example.test/c/{cid}",
        "created_at": "2026-01-01T00:00:00Z",
    }


def check(cid, name, status="completed", conclusion="success"):
    return {
        "id": cid,
        "name": name,
        "status": status,
        "conclusion": conclusion,
        "html_url": f"https://example.test/r/{cid}",
    }


def run(m=None, comments=(), files=(), commits=None, checks=(), base_merges=frozenset()):
    commits = commits if commits is not None else [{"sha": "a", "commit": {"message": "feat(x): add thing"}}]
    return pr_report.build_report(
        m or meta(), list(comments), list(files), commits, list(checks), base_merges=base_merges
    )


def heading(text):
    return text.splitlines()[1]


from sandbox import SandboxTestCase  # noqa: E402


class RealDataTests(SandboxTestCase):
    def report(self, n):
        files = load(f"pr{n}_files.json")
        plan = triage.build_result(n, "dev", triage.changed_paths(files), RULES)
        return pr_report.build_report(
            load(f"pr{n}_meta.json"),
            load(f"pr{n}_comments.json"),
            files,
            load(f"pr{n}_commits.json"),
            load(f"pr{n}_checks.json"),
            plan,
        )

    def test_pr41_all_pass_is_green(self):
        text = self.report(41)
        self.assertTrue(text.startswith(pr_report.MARKER))
        self.assertEqual(heading(text), "## 🟢 All reviewers pass and CI is green. **Orchestrator** merges.")
        for role in ("ai dev", "security", "software dev", "ticket alignment", "ui/ux"):
            self.assertIn(f"| [{role}](", text)
        self.assertIn("| 2&nbsp;·&nbsp;❌&nbsp;✅ | ✅ pass | — |", text)
        self.assertIn("**Size** · 7 files · +479 −27", text)
        self.assertIn("**Risk** · **S3** data or format, set by `src/check.rs`", text)

    def test_pr9_cleared_changes_is_due_for_re_review(self):
        text = self.report(9)
        self.assertEqual(heading(text), "## 🟡 **Orchestrator** runs reviewers: ui/ux.")
        self.assertIn("| 3&nbsp;·&nbsp;❌&nbsp;❌&nbsp;❌ | ❌ changes | — |", text)
        self.assertIn("**Size** · 8 files", text)


class ParsingTests(SandboxTestCase):
    def test_no_reviews_yet(self):
        self.assertIn("runs reviewers", heading(run(comments=[comment(1, "just a chat message")])))

    def test_pass_after_changes_clears_blocker(self):
        c = [
            comment(1, "Security: CHANGES\nB: src/a.rs:10 bad name. Fix: rename it."),
            comment(2, "B1 (src/a.rs:10): fixed in abc1234"),
            comment(3, "Security: PASS\nF: nit"),
        ]
        text = run(comments=c)
        self.assertIn("All reviewers pass", heading(text))
        self.assertIn("| 2&nbsp;·&nbsp;❌&nbsp;✅ | ✅ pass | — |", text)

    def test_open_blocker_until_fixed(self):
        c = [comment(1, "Security: CHANGES\nB: src/a.rs:10 bad name.\nB: src/b.rs:2 other")]
        c.append(comment(2, "B2 (src/b.rs:2): fixed in abc1234"))
        text = run(comments=c)
        self.assertTrue(heading(text).startswith(BLOCKED), heading(text))
        self.assertIn(
            "| [security](https://example.test/c/1) | 1&nbsp;·&nbsp;❌ | ❌ changes | src/a.rs:10 bad name. |", text
        )
        self.assertNotIn("src/b.rs:2 other", text)

    def test_full_word_blocker_label_counts_blockers(self):
        c = [comment(1, "Security: CHANGES\nBlocker: src/a.rs:10 bad name.\nBlocker: src/b.rs:2 other")]
        text = run(comments=c)
        self.assertIn("**Worker** fixes 2 blockers below", heading(text))
        self.assertIn("src/a.rs:10 bad name.", text)
        self.assertIn("src/b.rs:2 other", text)

    def test_follow_up_label_is_a_note_not_a_blocker(self):
        c = [comment(1, "Security: PASS\nFollow-up: tidy the helper names.\nF: old short label.")]
        text = run(comments=c)
        self.assertIn("All reviewers pass", heading(text))
        self.assertIn("tidy the helper names.", text)
        self.assertIn("old short label.", text)

    def test_follow_up_does_not_count_as_blocker(self):
        c = [comment(1, "Security: CHANGES\nBlocker: src/a.rs:10 bad name.\nFollow-up: nit.")]
        text = run(comments=c)
        self.assertIn("src/a.rs:10 bad name.", text)
        self.assertNotIn("nit.", text.split("src/a.rs:10 bad name.")[1].split("\n")[0])

    def test_blocker_word_fixed_in_clears_blocker(self):
        c = [
            comment(1, "Security: CHANGES\nBlocker: src/a.rs:10 bad name.\nBlocker: src/b.rs:2 other"),
            comment(2, "Blocker 1 fixed in abc1234"),
        ]
        text = run(comments=c)
        self.assertNotIn("bad name.", text)
        self.assertIn("src/b.rs:2 other", text)
        self.assertIn("**Worker** fixes 1 blocker below", heading(text))

    def test_blocker_word_without_space_clears_blocker(self):
        c = [
            comment(1, "Security: CHANGES\nBlocker: src/a.rs:10 bad name."),
            comment(2, "Blocker1 fixed in abc1234"),
        ]
        text = run(comments=c)
        self.assertNotIn("bad name.", text)
        self.assertNotIn("**Worker** fixes", heading(text))

    def test_old_short_labels_still_parse(self):
        c = [
            comment(1, "Security: CHANGES\nB: src/a.rs:10 bad name.\nF: nit"),
            comment(2, "B1 (src/a.rs:10): fixed in abc1234"),
        ]
        text = run(comments=c)
        self.assertNotIn("bad name.", text)
        self.assertNotIn("**Worker** fixes", heading(text))
        self.assertIn("nit", text)

    def test_two_roles_different_rounds(self):
        c = [
            comment(1, "Security: PASS"),
            comment(2, "UI/UX: CHANGES\nB: x.rs:1 a"),
            comment(3, "UI/UX: CHANGES\nB: x.rs:2 b"),
            comment(4, "UI/UX: PASS"),
        ]
        text = run(comments=c)
        self.assertIn("| [security](https://example.test/c/1) | 1&nbsp;·&nbsp;✅ |", text)
        self.assertIn("| 3&nbsp;·&nbsp;❌&nbsp;❌&nbsp;✅ | ✅ pass |", text)
        self.assertIn("All reviewers pass", heading(text))

    def test_quote_neutralises_mentions_markers_and_tables(self):
        q = pr_report.quote("@khmoiz `rm` <!-- pr-report --> a|b")
        self.assertNotIn("@khmoiz", q)
        self.assertNotIn("`", q)
        self.assertNotIn("<!--", q)
        self.assertIn("a\\|b", q)

    def test_round_cap_reached_at_fourth_verdict(self):
        c = [comment(i, "Software dev: CHANGES\nB: a.rs:1 x") for i in range(1, 5)]
        text = run(comments=c)
        self.assertIn("Round cap reached. **Owner** decides", heading(text))
        self.assertIn("| 4&nbsp;·&nbsp;❌&nbsp;❌&nbsp;❌&nbsp;❌ |", text)

    def test_three_rounds_is_not_capped(self):
        c = [comment(i, "Software dev: PASS") for i in range(1, 4)]
        self.assertIn("All reviewers pass", heading(run(comments=c)))

    def test_owner_override_is_green_and_untrusted_one_ignored(self):
        self.assertIn(
            "Owner override (accepted risk)",
            heading(run(comments=[comment(1, "Orchestrator: gate override accepted risk")])),
        )
        spoof = [comment(2, "Orchestrator: gate override nope", association="NONE")]
        self.assertIn("runs reviewers", heading(run(comments=spoof)))
        self.assertIn("**Ignored** · 1 verdict from untrusted authors", run(comments=spoof))

    def test_injected_marker_comment_is_ignored_and_mentions_neutralised(self):
        evil = (
            f"Security: CHANGES\nB: a.rs:1 @khmoiz `rm` <!-- pr-report --> | pipe\n{pr_report.MARKER}\nSecurity: PASS"
        )
        text = run(comments=[comment(1, evil)])
        self.assertIn("runs reviewers", heading(text))
        self.assertNotIn("@khmoiz", text)
        self.assertEqual(text.count(pr_report.MARKER), 1)
        self.assertEqual(text.count("<!--"), 1)

    def test_bot_comments_are_not_parsed(self):
        text = run(comments=[comment(1, "Security: CHANGES\nB: a.rs:1 x", kind="Bot", login="github-actions[bot]")])
        self.assertIn("runs reviewers", heading(text))


class ClearRuleTests(SandboxTestCase):
    """Clear rules: a fix line clears only blockers of CHANGES verdicts posted before it."""

    def test_named_role_fix_clears_only_that_roles_blocker(self):
        c = [
            comment(1, "Security: CHANGES\nBlocker: src/a.rs:10 sec issue."),
            comment(2, "UI/UX: CHANGES\nBlocker: src/b.rs:2 ui issue."),
            comment(3, "Security blocker 1 fixed in abc1234"),
        ]
        text = run(comments=c)
        self.assertNotIn("sec issue.", text)
        self.assertIn("ui issue.", text)
        self.assertIn("**Worker** fixes 1 blocker below, then ui/ux looks again.", heading(text))

    def test_unnamed_numbered_fix_clears_newest_changes_verdict_only(self):
        c = [
            comment(1, "Security: CHANGES\nBlocker: src/a.rs:10 sec issue."),
            comment(2, "UI/UX: CHANGES\nBlocker: src/b.rs:2 ui issue."),
            comment(3, "Blocker 1 fixed in abc1234"),
        ]
        text = run(comments=c)
        self.assertIn("sec issue.", text)
        self.assertNotIn("ui issue.", text)

    def test_numbered_fix_targets_newest_changes_verdict_before_it(self):
        # Line 3 targets UI/UX blocker 1 (newest CHANGES before it). Line 4 names Security.
        c = [
            comment(1, "Security: CHANGES\nBlocker: src/a.rs:10 sec issue."),
            comment(2, "UI/UX: CHANGES\nBlocker: src/b.rs:2 ui issue."),
            comment(3, "Blocker 1 fixed in abc1234"),
            comment(4, "Security blocker 1 fixed in abc1234"),
        ]
        text = run(comments=c)
        self.assertNotIn("sec issue.", text)
        self.assertNotIn("ui issue.", text)

    def test_fix_line_posted_before_the_verdict_clears_nothing(self):
        c = [
            comment(1, "Blocker 1 fixed in abc1234"),
            comment(2, "Security: CHANGES\nBlocker: src/a.rs:10 sec issue."),
        ]
        text = run(comments=c)
        self.assertIn("sec issue.", text)
        self.assertIn("**Worker** fixes 1 blocker below", heading(text))

    def test_named_fix_for_another_role_does_not_clear(self):
        c = [
            comment(1, "Security: CHANGES\nBlocker: src/a.rs:10 sec issue."),
            comment(2, "UI/UX blocker 1 fixed in abc1234"),
        ]
        text = run(comments=c)
        self.assertIn("sec issue.", text)

    def test_file_line_clear_matches_whole_token_only(self):
        c = [
            comment(1, "Security: CHANGES\nBlocker: src/a.rs:10 ten issue.\nBlocker: src/a.rs:1 one issue."),
            comment(2, "src/a.rs:1 fixed in abc1234"),
        ]
        text = run(comments=c)
        self.assertIn("ten issue.", text)
        self.assertNotIn("one issue.", text)

    def test_file_line_clear_of_a_longer_line_number_keeps_the_shorter(self):
        # Old code: "src/a.rs:10 fixed in" cleared the blocker on src/a.rs:1 (substring match).
        c = [
            comment(1, "Security: CHANGES\nBlocker: src/a.rs:1 one issue."),
            comment(2, "src/a.rs:10 fixed in abc1234"),
        ]
        text = run(comments=c)
        self.assertIn("one issue.", text)

    def test_file_line_clear_matches_the_exact_location(self):
        c = [
            comment(1, "Security: CHANGES\nBlocker: src/a.rs:10 ten issue."),
            comment(2, "src/a.rs:10 fixed in abc1234"),
        ]
        text = run(comments=c)
        self.assertNotIn("ten issue.", text)

    def test_lowercase_or_mixed_case_labels_are_prose(self):
        c = [
            comment(
                1, "Security: CHANGES\nblocker: src/x.rs:1 prose.\nb: src/y.rs:2 prose.\nBlocker: src/a.rs:10 real."
            ),
        ]
        text = run(comments=c)
        self.assertIn("**Worker** fixes 1 blocker below", heading(text))
        self.assertIn("real.", text)
        self.assertNotIn("prose.", text)


class BaseMergeTests(SandboxTestCase):
    PR_FILES = [{"filename": "src/a.rs"}]

    def timed(self, cid, body, when):
        c = comment(cid, body)
        c["created_at"] = when
        return c

    def commit(self, sha, message, when, parents=1):
        return {
            "sha": sha,
            "parents": [{"sha": f"{sha}-p{i}"} for i in range(parents)],
            "commit": {"message": message, "committer": {"date": when}},
        }

    def verdicts(self):
        return [
            self.timed(1, "Security: CHANGES\nB: a.rs:1 x", "2026-12-03T08:00:00Z"),
            self.timed(2, "Security: PASS", "2026-12-03T09:00:00Z"),
        ]

    def base_merges(self, commits, compare_files):
        """Run the real detection with the compare call P1...M mocked to return `compare_files`."""
        body = json.dumps({"files": [{"filename": f} for f in compare_files]})
        with mock.patch.object(pr_report, "gh_api", return_value=body) as api:
            found = pr_report.base_merge_shas("o/r", commits, self.PR_FILES)
        return found, api

    def test_base_merge_touching_no_pr_file_keeps_pass(self):
        commits = [
            self.commit("a", "fix(x): real", "2026-12-03T07:00:00Z"),
            self.commit("m", "Merge branch 'main' into fix/x", "2026-12-03T10:00:00Z", parents=2),
        ]
        found, api = self.base_merges(commits, ["README.md"])
        self.assertEqual(found, {"m"})
        self.assertEqual([c.args[0] for c in api.call_args_list], ["repos/o/r/compare/m-p0...m"])
        text = run(comments=self.verdicts(), commits=commits, base_merges=found)
        self.assertIn("All reviewers pass", heading(text))
        self.assertNotIn("re-review", text)

    def test_stacked_merge_of_squashed_branch_keeps_pass(self):
        commits = [
            self.commit("a", "fix(x): real", "2026-12-03T07:00:00Z"),
            self.commit("m", "Merge branch 'feat/y' into fix/x", "2026-12-03T10:00:00Z", parents=2),
        ]
        found, _ = self.base_merges(commits, ["src/y.rs"])
        self.assertEqual(found, {"m"})
        text = run(comments=self.verdicts(), commits=commits, base_merges=found)
        self.assertIn("All reviewers pass", heading(text))
        self.assertNotIn("re-review", text)

    def test_merge_adding_code_the_base_lacks_is_stale(self):
        commits = [
            self.commit("a", "fix(x): real", "2026-12-03T07:00:00Z"),
            self.commit("m", "Merge branch 'feat/y' into fix/x", "2026-12-03T10:00:00Z", parents=2),
        ]
        found, _ = self.base_merges(commits, ["src/a.rs"])
        self.assertEqual(found, set())
        text = run(comments=self.verdicts(), commits=commits, base_merges=found)
        self.assertIn("⚠️ re-review", text)

    def test_merge_adding_file_the_base_lacks_counts_as_push(self):
        commits = [
            self.commit("a", "fix(x): real", "2026-12-03T07:00:00Z"),
            self.commit("m", "Merge branch 'feat/y' into fix/x", "2026-12-03T10:00:00Z", parents=2),
        ]
        pr_files = [{"filename": "src/a.rs"}, {"filename": "src/new.py"}]
        body = json.dumps({"files": [{"filename": "src/new.py"}]})
        with mock.patch.object(pr_report, "gh_api", return_value=body):
            found = pr_report.base_merge_shas("o/r", commits, pr_files)
        self.assertNotIn("m", found)

    def test_merge_changing_pr_file_is_stale(self):
        commits = [
            self.commit("a", "fix(x): real", "2026-12-03T07:00:00Z"),
            self.commit("m", "Merge branch 'main' into fix/x", "2026-12-03T10:00:00Z", parents=2),
        ]
        found, _ = self.base_merges(commits, ["README.md", "src/a.rs"])
        self.assertEqual(found, set())
        text = run(comments=self.verdicts(), commits=commits, base_merges=found)
        self.assertIn("runs reviewers: security", heading(text))
        self.assertIn("⚠️ re-review", text)

    def test_hand_merge_message_does_not_matter(self):
        commits = [
            self.commit("a", "fix(x): real", "2026-12-03T07:00:00Z"),
            self.commit("m", "resolve stuff", "2026-12-03T10:00:00Z", parents=2),
        ]
        found, _ = self.base_merges(commits, ["docs/x.md"])
        self.assertEqual(found, {"m"})
        text = run(comments=self.verdicts(), commits=commits, base_merges=found)
        self.assertIn("All reviewers pass", heading(text))

    def test_real_fix_after_pass_is_stale_even_with_base_merge_last(self):
        commits = [
            self.commit("f", "fix(x): real", "2026-12-03T10:00:00Z"),
            self.commit("m", "Merge branch 'main' into fix/x", "2026-12-03T11:00:00Z", parents=2),
        ]
        found, _ = self.base_merges(commits, ["README.md"])
        text = run(comments=self.verdicts(), commits=commits, base_merges=found)
        self.assertIn("runs reviewers: security", heading(text))
        self.assertIn("⚠️ re-review", text)


class RequiredRolesTests(SandboxTestCase):
    def plan(self):
        return triage.build_result(80, "main", ["src/actions.rs"], RULES)

    def test_level_and_required_roles_with_missing(self):
        c = [comment(1, "Security: PASS"), comment(2, "Software dev: CHANGES\nB: a.rs:1 x")]
        text = pr_report.build_report(
            meta(), c, [], [{"sha": "a", "commit": {"message": "feat(x): y"}}], [], self.plan()
        )
        self.assertIn("**Risk** · **S4** runs commands or CI", text)
        self.assertIn("| UI/UX | 0 | ⏳ not run | — |", text)
        self.assertIn("| [software dev](https://example.test/c/2) | 1&nbsp;·&nbsp;❌ | ❌ changes | a.rs:1 x |", text)
        self.assertIn("| [security](https://example.test/c/1) | 1&nbsp;·&nbsp;✅ | ✅ pass | — |", text)
        self.assertTrue(heading(text).startswith(BLOCKED), heading(text))

    def test_all_required_roles_pass_is_green(self):
        c = [
            comment(i, f"{role}: PASS")
            for i, role in enumerate(("UI/UX", "Software dev", "alignment", "AI dev", "Security"), 1)
        ]
        text = pr_report.build_report(
            meta(), c, [], [{"sha": "a", "commit": {"message": "feat(x): y"}}], [], self.plan()
        )
        self.assertIn("All reviewers pass", heading(text))
        self.assertIn("| [alignment](https://example.test/c/3) | 1&nbsp;·&nbsp;✅ | ✅ pass | — |", text)

    def test_no_plan_no_risk_line(self):
        self.assertNotIn("**Risk**", run(comments=[comment(1, "Security: PASS")]))


class CheckAndFileTests(SandboxTestCase):
    def test_pending_check_waits_on_ci(self):
        text = run(
            comments=[comment(1, "Security: PASS")], checks=[check(1, "ci", status="in_progress", conclusion=None)]
        )
        self.assertIn("Waiting on CI (ci)", heading(text))
        self.assertIn("**CI** · 0 of 1 checks pass · [ci](https://example.test/r/1) running", text)

    def test_failed_check_asks_for_changes(self):
        text = run(comments=[comment(1, "Security: PASS")], checks=[check(1, "ci", conclusion="failure")])
        self.assertEqual(heading(text), "## 🔴 **Worker** fixes failing checks: ci.")
        self.assertIn("[ci](https://example.test/r/1) failure", text)

    def test_latest_run_per_check_name_wins(self):
        checks = [check(1, "ci", conclusion="failure"), check(2, "ci", conclusion="success")]
        text = run(comments=[comment(1, "Security: PASS")], checks=checks)
        self.assertNotIn("[ci]", text)
        self.assertIn("**CI** · 1 of 1 checks pass", text)
        self.assertIn("All reviewers pass", heading(text))

    def test_gate_and_report_checks_do_not_count_as_ci(self):
        checks = [
            check(1, "review-gate", conclusion="failure"),
            check(2, "caller / report", status="in_progress", conclusion=None),
        ]
        text = run(comments=[comment(1, "Security: PASS")], checks=checks)
        self.assertIn("**CI** · 0 of 0 checks pass", text)
        self.assertIn("All reviewers pass", heading(text))

    def test_200_files_all_counted_and_listed(self):
        files = [{"filename": f"f{i:03}.rs", "status": "modified", "additions": i, "deletions": 0} for i in range(200)]
        text = run(comments=[comment(1, "Security: PASS")], files=files)
        self.assertIn("**Size** · 200 files", text)
        self.assertIn("`f199.rs`", text)


class TitleTests(SandboxTestCase):
    def fake_gh(self, path, method=None, body=None):
        if path == "repos/o/r/pulls/5":
            return json.dumps(
                {
                    "number": 5,
                    "title": "t",
                    "body": "Closes #18 and fixes #99",
                    "base": {"ref": "main"},
                    "head": {"sha": "abc"},
                }
            )
        if path == "repos/o/r/issues/18":
            return json.dumps({"title": "feat(report): approved PR view layout"})
        if path == "repos/o/r/issues/99":
            raise pr_report.GhError("gh api failed: 404")
        if "check-runs" in path:
            return json.dumps({"check_runs": []})
        return "[]"

    def test_fetch_looks_up_each_ticket_once_and_keeps_number_on_error(self):
        with mock.patch.object(pr_report, "gh_api", side_effect=self.fake_gh) as gh:
            data = pr_report.fetch("o/r", 5)
        self.assertEqual(data["titles"], {18: "feat(report): approved PR view layout", 99: None})
        looked_up = [
            c.args[0]
            for c in gh.call_args_list
            if c.args[0].startswith("repos/o/r/issues/") and "comments" not in c.args[0]
        ]
        self.assertEqual(looked_up, ["repos/o/r/issues/18", "repos/o/r/issues/99"])

    def test_ticket_line_shows_title_or_number_only(self):
        text = pr_report.build_report(
            meta(body="Closes #18, fixes #99"),
            [comment(1, "Security: PASS")],
            [],
            [{"sha": "a", "commit": {"message": "feat(x): y"}}],
            [],
            titles={18: "feat(report): approved PR view layout", 99: None},
        )
        self.assertIn("**Why** · #18 feat(report): approved PR view layout · #99  ", text)


class SnapshotTests(SandboxTestCase):
    """Each synthetic PR in fixtures/view_cases.json renders the approved layout, byte for byte (view_<case>.md)."""

    HEADINGS = {
        "merged_followups": "## 🟣 Merged 2026-12-02. 2 follow-ups to file as tickets (**orchestrator**).",
        "open_waiting": "## 🟡 **Orchestrator** runs reviewers: software dev, alignment.",
        "open_blocker": "## 🔴 **Worker** fixes 1 blocker below, then ui/ux looks again.",
        "round_cap": "## 🔴 Round cap reached. **Owner** decides: merge, or split the ticket.",
        "override": "## 🟢 Owner override (accepted risk). **Orchestrator** merges.",
    }

    def render(self, case):
        plan = triage.build_result(case["meta"]["number"], "main", triage.changed_paths(case["files"]), RULES)
        return pr_report.build_report(
            case["meta"],
            case["comments"],
            case["files"],
            case["commits"],
            case["checks"],
            plan,
            case["titles"],
            pr_report.parse_time(case["now"]),
        )

    def test_each_case_has_its_heading_and_matches_snapshot(self):
        cases = load("view_cases.json")
        self.assertEqual(set(cases), set(self.HEADINGS))
        for name, expected_heading in self.HEADINGS.items():
            with self.subTest(case=name):
                text = self.render(cases[name])
                self.assertEqual(heading(text), expected_heading)
                with open(os.path.join(FIXTURES, f"view_{name}.md"), encoding="utf-8") as fh:
                    self.assertEqual(text + "\n", fh.read())


class SafetyTests(SandboxTestCase):
    def test_pr_number_must_be_digits(self):
        for bad in ("41; rm", "", "-1", "1e3", "12345678901"):
            with self.assertRaises(Exception):
                pr_report.validate_pr(bad)
        self.assertEqual(pr_report.validate_pr("41"), 41)

    def test_gh_called_with_argv_list_no_shell(self):
        fake = mock.Mock(returncode=0, stdout="{}", stderr="")
        with mock.patch.object(pr_report.subprocess, "run", return_value=fake) as run_mock:
            pr_report.gh_api("repos/x/y/pulls/1")
        args, kwargs = run_mock.call_args
        self.assertIsInstance(args[0], list)
        self.assertFalse(kwargs.get("shell", False))
        self.assertEqual(args[0][0], "gh")


class RoleAliasTest(SandboxTestCase):
    def test_ticket_alignment_counts_as_alignment(self):
        roles = [{"role": "Ticket alignment", "status": "PASS"}]
        self.assertEqual(pr_report.find_role(roles, "alignment"), roles[0])
        self.assertIsNone(pr_report.find_role([{"role": "Not alignment", "status": "PASS"}], "alignment"))


class RulesTests(SandboxTestCase):
    def test_defaults_when_rules_omit_areas_and_names(self):
        self.assertEqual(pr_report.area_table(RULES)[0][0], "CI and automation")
        self.assertEqual(pr_report.level_meaning(RULES, "S0"), "docs only")

    def test_areas_table_from_rules_replaces_defaults(self):
        rules = {"areas": {"Code": r"\.rs$", "Rest": r"."}}
        self.assertEqual(pr_report.area_table(rules), [("Code", r"\.rs$"), ("Rest", ".")])
        self.assertEqual(pr_report.area_of("a/b.rs", pr_report.area_table(rules)), "Code")

    def test_rules_validator_rejects_bad_area_pattern(self):
        with self.assertRaises(Exception):
            triage.validate_rules(dict(RULES, areas={"Broken": "("}))


class SmallDiffViewTests(SandboxTestCase):
    def test_small_pr_view_lists_only_small_roles(self):
        fd, rules = tempfile.mkstemp(suffix=".toml")
        self.addCleanup(os.unlink, rules)
        with (
            os.fdopen(fd, "w", encoding="utf-8") as fh,
            open(os.path.join(FIXTURES, "review-rules.toml"), encoding="utf-8") as src,
        ):
            fh.write(src.read() + "\n[small_diff]\n")
        data = {
            "meta": meta(),
            "comments": [],
            "files": [{"filename": ".github/workflows/ci.yml", "additions": 1, "deletions": 1, "status": "modified"}],
            "commits": [],
            "checks": [],
            "titles": {},
            "base_merges": set(),
        }
        out = io.StringIO()
        with mock.patch.object(pr_report, "fetch", return_value=data), contextlib.redirect_stdout(out):
            pr_report.main(["1", "--repo", "khmoiz/loopview", "--rules", rules])
        body = out.getvalue()
        self.assertIn("| security |", body)
        self.assertIn("| alignment |", body)
        self.assertNotIn("| UI/UX |", body)
        self.assertNotIn("| software dev |", body)


class QuoteLinkTest(SandboxTestCase):
    def test_no_fake_link_or_image(self):
        out = pr_report.quote("![x](https://evil.test/a.png) [ok](https://evil.test)")
        self.assertNotIn("](", out.replace("\\]", ""))
        self.assertTrue(out.startswith("\\!\\["))


class VerdictPunctuationTests(SandboxTestCase):
    def test_trailing_period_and_dash_still_read_as_verdict(self):
        self.assertEqual(pr_report.verdict_line("alignment: PASS."), ("alignment", "PASS"))
        self.assertEqual(pr_report.verdict_line("alignment: PASS \u2014"), ("alignment", "PASS"))
        self.assertEqual(pr_report.verdict_line("Security: CHANGES!"), ("security", "CHANGES"))

    def test_text_after_the_verdict_is_still_not_a_verdict(self):
        self.assertIsNone(pr_report.verdict_line("alignment: PASS because the diff is right"))

    def test_role_case_does_not_split_one_role(self):
        self.assertEqual(pr_report.verdict_line("Software dev: CHANGES"), ("software dev", "CHANGES"))
        self.assertEqual(pr_report.verdict_line("software dev: PASS"), ("software dev", "PASS"))


if __name__ == "__main__":
    unittest.main()
