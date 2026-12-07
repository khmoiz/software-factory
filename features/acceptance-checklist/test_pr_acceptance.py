"""Tests for features/acceptance-checklist/pr_acceptance.py. Run: python3 -m unittest discover -s features/acceptance-checklist -p 'test_*.py'"""

import pathlib
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
SCRIPT = HERE / "pr_acceptance.py"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "agent-review-gate" / "scripts" / "tests"))
import pr_acceptance as pa  # noqa: E402

from sandbox import SandboxTestCase  # noqa: E402

ISSUE = """## Goal

Synthetic goal.

## Acceptance

- [ ] First item covers the parser tests
- [ ] Second item covers the report output
- [ ] Third item covers the docs page

## Notes

- [ ] not an acceptance item
"""

FULL = """## What

Adds the check.

Closes #7

Done: First item covers the parser tests. Checked: python3 -m unittest gives 3 OK
Done: Second item covers the report output. Checked: python3 -m unittest gives 3 OK
Done: Third item covers the docs page. Checked: grep -n docs README.md gives 1 hit
"""


class PrAcceptanceTests(SandboxTestCase):
    def test_missing_item_fails_and_is_named(self):
        body = FULL.replace("Done: Third item covers the docs page. Checked: grep -n docs README.md gives 1 hit\n", "")
        problems = pa.check(body, ISSUE)
        self.assertEqual(problems, ["no Done:/Skipped: line for acceptance item: Third item covers the docs page"])

    def test_closes_with_skipped_fails(self):
        body = FULL.replace(
            "Done: Third item covers the docs page. Checked: grep -n docs README.md gives 1 hit",
            "Skipped: Third item covers the docs page. Reason: docs page is out of scope",
        )
        problems = pa.check(body, ISSUE)
        self.assertEqual(len(problems), 1)
        self.assertIn("Closes", problems[0])

    def test_refs_with_skipped_passes(self):
        body = FULL.replace("Closes #7", "Refs #7").replace(
            "Done: Third item covers the docs page. Checked: grep -n docs README.md gives 1 hit",
            "Skipped: Third item covers the docs page. Reason: docs page is out of scope",
        )
        self.assertEqual(pa.check(body, ISSUE), [])

    def test_many_unclosed_comment_openers_is_linear(self):
        body = "<!--" * 16000  # 64 KB, no closer
        start = time.perf_counter()
        pa.check(body, ISSUE)
        self.assertLess(time.perf_counter() - start, 1.0)

    def test_skipped_without_reason_names_the_rule(self):
        body = FULL.replace("Closes #7", "Refs #7").replace(
            "Done: Third item covers the docs page. Checked: grep -n docs README.md gives 1 hit",
            "Skipped: Third item covers the docs page. Docs are out of scope",
        )
        self.assertEqual(
            pa.check(body, ISSUE),
            ["Skipped: line for acceptance item needs `Reason: <why>`: Third item covers the docs page"],
        )

    def test_full_body_passes(self):
        self.assertEqual(pa.check(FULL, ISSUE), [])

    def test_done_without_checked_fails(self):
        body = FULL.replace("Checked: grep -n docs README.md gives 1 hit", "")
        self.assertEqual(len(pa.check(body, ISSUE)), 1)

    def test_done_without_checked_names_the_rule(self):
        body = FULL.replace("Checked: grep -n docs README.md gives 1 hit", "")
        self.assertEqual(
            pa.check(body, ISSUE),
            ["Done: line for acceptance item needs `Checked: <run>`: Third item covers the docs page"],
        )

    def test_refs_ticked_item_needs_no_line(self):
        body = FULL.replace("Closes #7", "Refs #7").replace(
            "Done: First item covers the parser tests. Checked: python3 -m unittest gives 3 OK\n", ""
        )
        self.assertEqual(pa.check(body, ISSUE.replace("- [ ] First", "- [x] First")), [])

    def test_refs_on_closed_issue_needs_no_lines(self):
        body = "## What\n\nAdds the check.\n\nRefs #7\n"
        self.assertEqual(pa.check(body, ISSUE, issue_closed=True), [])

    def test_html_comment_does_not_count_as_line(self):
        body = FULL.replace("Done: Third", "<!-- Done: Third item covers the docs page. Checked: x gives y -->\n")
        self.assertEqual(len(pa.check(body, ISSUE)), 1)

    def test_items_only_from_acceptance_section(self):
        self.assertEqual(
            pa.acceptance_items(ISSUE),
            [
                "First item covers the parser tests",
                "Second item covers the report output",
                "Third item covers the docs page",
            ],
        )

    def test_cli_offline_fixture_fails_on_two_lines(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        issue = pathlib.Path(d.name, "issue.md")
        issue.write_text(ISSUE, encoding="utf-8")
        body = pathlib.Path(d.name, "body.md")
        body.write_text(
            FULL.replace("Done: Third item covers the docs page. Checked: grep -n docs README.md gives 1 hit\n", ""),
            encoding="utf-8",
        )
        r = subprocess.run(
            [sys.executable, str(SCRIPT), str(body), "--issue-body", str(issue)],
            capture_output=True,
            text=True,
            env=self.sandbox_env(),
        )
        self.assertEqual(r.returncode, 1)
        self.assertIn("Third item covers the docs page", r.stdout)

    def test_fixes_pr_merged_passes(self):
        body = FULL + "\nFixes-PR: #120\n"
        self.assertEqual(pa.fixes_problems(body, "khmoiz/software-factory", lambda n, r: "MERGED"), [])

    def test_fixes_pr_open_or_unknown_fails_with_message(self):
        body = FULL + "\nFixes-PR: #121\n"
        for state in ("OPEN", "UNKNOWN"):
            problems = pa.fixes_problems(body, "khmoiz/software-factory", lambda n, r, s=state: s)
            self.assertEqual(
                problems, [f"Fixes-PR: #121 must name a merged PR in khmoiz/software-factory; found {state}."]
            )

    def test_no_fixes_line_passes(self):
        self.assertEqual(pa.fixes_problems(FULL, "khmoiz/software-factory", lambda n, r: "OPEN"), [])

    def test_fixes_pr_comment_ignored(self):
        body = FULL + "\n<!-- Fixes-PR: #99 -->\n"
        self.assertEqual(pa.fixes_problems(body, "khmoiz/software-factory", lambda n, r: "OPEN"), [])

    def test_fixes_pr_template_placeholder_fails(self):
        body = FULL + "\nFixes-PR: #N\n"
        problems = pa.fixes_problems(body, "khmoiz/software-factory", lambda n, r: "MERGED")
        self.assertEqual(
            problems,
            [
                "Fixes-PR line must read `Fixes-PR: #<number>` or `Fixes-PR: none` (alone on the line; put any reason on the next line); found `Fixes-PR: #N`."
            ],
        )

    def test_fixes_pr_none_with_reason_fails_and_names_both_forms(self):
        body = FULL + "\nFixes-PR: none (the pin script)\n"
        problems = pa.fixes_problems(body, "khmoiz/software-factory", lambda n, r: "OPEN")
        self.assertEqual(len(problems), 1)
        self.assertIn("Fixes-PR: none", problems[0])
        self.assertIn("Fixes-PR: #<number>", problems[0])

    def test_fixes_pr_without_hash_fails(self):
        body = FULL + "\nFixes-PR: 120\n"
        problems = pa.fixes_problems(body, "khmoiz/software-factory", lambda n, r: "MERGED")
        self.assertEqual(
            problems,
            [
                "Fixes-PR line must read `Fixes-PR: #<number>` or `Fixes-PR: none` (alone on the line; put any reason on the next line); found `Fixes-PR: 120`."
            ],
        )

    def test_fixes_pr_non_digit_fails(self):
        body = FULL + "\nFixes-PR: #abc\n"
        problems = pa.fixes_problems(body, "khmoiz/software-factory", lambda n, r: "MERGED")
        self.assertEqual(
            problems,
            [
                "Fixes-PR line must read `Fixes-PR: #<number>` or `Fixes-PR: none` (alone on the line; put any reason on the next line); found `Fixes-PR: #abc`."
            ],
        )

    def test_fixes_pr_empty_value_fails(self):
        body = FULL + "\nFixes-PR:\n"
        problems = pa.fixes_problems(body, "khmoiz/software-factory", lambda n, r: "MERGED")
        self.assertEqual(
            problems,
            [
                "Fixes-PR line must read `Fixes-PR: #<number>` or `Fixes-PR: none` (alone on the line; put any reason on the next line); found `Fixes-PR:`."
            ],
        )

    def test_fix_title_without_line_fails(self):
        problems = pa.fixes_problems(FULL, "khmoiz/software-factory", lambda n, r: "MERGED", "fix(gate): x")
        self.assertEqual(
            problems,
            ["fix PR needs one line: `Fixes-PR: #N` (a merged PR in khmoiz/software-factory) or `Fixes-PR: none`."],
        )

    def test_fix_title_with_none_passes(self):
        body = FULL + "\nFixes-PR: none\n"
        self.assertEqual(pa.fixes_problems(body, "khmoiz/software-factory", lambda n, r: "OPEN", "fix: x"), [])

    def test_fix_title_with_merged_pr_passes(self):
        body = FULL + "\nFixes-PR: #120\n"
        self.assertEqual(pa.fixes_problems(body, "khmoiz/software-factory", lambda n, r: "MERGED", "fix: x"), [])

    def test_feat_title_without_line_passes(self):
        self.assertEqual(pa.fixes_problems(FULL, "khmoiz/software-factory", lambda n, r: "OPEN", "feat: x"), [])

    def test_two_fixes_pr_lines_fail(self):
        body = FULL + "\nFixes-PR: #120\nFixes-PR: #121\n"
        problems = pa.fixes_problems(body, "khmoiz/software-factory", lambda n, r: "MERGED")
        self.assertEqual(problems, ["Fixes-PR: 2 lines found; keep one line."])

    def test_cli_fixes_pr_open_fails_without_link(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        body = pathlib.Path(d.name, "body.md")
        body.write_text("## What\n\nNo ticket.\n\nFixes-PR: #1\n", encoding="utf-8")
        with mock.patch.object(pa, "pr_state", lambda n, r: "OPEN"):
            rc = pa.main([str(body), "--repo", "khmoiz/software-factory"])
        self.assertEqual(rc, 1)

    def test_no_link_skips(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        body = pathlib.Path(d.name, "body.md")
        body.write_text("## What\n\nNo ticket.\n", encoding="utf-8")
        r = subprocess.run(
            [sys.executable, str(SCRIPT), str(body)], capture_output=True, text=True, env=self.sandbox_env()
        )
        self.assertEqual(r.returncode, 0)
        self.assertIn("skipped", r.stdout)


if __name__ == "__main__":
    unittest.main()
