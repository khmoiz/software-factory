# Acceptance checklist

A PR body lists every acceptance item of its linked issue. Each item gets one line: done with proof, or skipped with a reason.

## Why

An acceptance item can drop out of a PR in silence. Software-factory PR 95 left out the merge-step record that issue 94 asked for. Loopview PR 411 skipped the TUI panel and the MCP fields and still wrote `Closes #408`. The idea comes from pstack: copy the checklist word for word, keep each item visible, and record a skip with its reason.

## How it works

`pr_acceptance.py` reads the PR body and finds the linked issue: the first `Closes #N` or `Refs #N` (or `Refs owner/repo#N`). HTML comments are ignored. It reads the `- [ ]` lines under `## Acceptance` in the issue body. A `Refs` PR needs lines only for unticked items, and none when the issue is closed. It fails when:

- an item has no `Done:` line with `Checked:`, and no `Skipped:` line with `Reason:`. Each item is matched by its full text or its first 6 words.
- the body says `Closes` and has any `Skipped:` line. Use `Refs` for a partial change.

No linked issue: the check passes and prints that it was skipped.

The issue body comes from `gh issue view`. `--issue-body FILE` reads a file instead, so the check runs offline.

Line format:

```
Done: <item text>. Checked: <command> gives <result>
Skipped: <item text>. Reason: <reason>
```

The PR-body workflow (`.github/workflows/reusable-pr-body.yml`) runs the script after the ste-lint step. It needs `issues: read` and `GH_TOKEN`.

## Files

| File | Content |
|---|---|
| `pr_acceptance.py` | The check. Stdlib only. |
| `test_pr_acceptance.py` | Tests. Use the sandbox base (`agent-review-gate/scripts/tests/sandbox.py`). |
| `README.md` | This record. |

The hook in existing files: the workflow step, the `## Acceptance` block in `.github/pull_request_template.md`, and one rule in `skills/pr-review-gate/SKILL.md` (worker report).

## Test

```sh
python3 -m unittest discover -s features/acceptance-checklist -p 'test_*.py'
```

Cases: a synthetic issue with 3 items and a body with 2 lines fails and names the missing item. A `Closes` body with a `Skipped:` line fails. A `Refs` body with a `Skipped:` line passes. A full body passes. A `Done:` line without `Checked:` fails. An HTML comment does not count as a line. No link: skipped. The test module imports the module from this folder. On main the module does not exist, so the test module fails to import (errors=1).

## Review record

Not reviewed yet.
