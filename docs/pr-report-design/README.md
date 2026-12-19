---
type: reference
status: active
tags: [pr-report, design]
relatedTo: [agent-review-gate/README.md]
---

# PR report design

These pages are the approved Combined design of the PR report. They are a reference for a person who changes the report. No workflow reads them and nobody hosts them.

`agent-review-gate/scripts/pr_report.py` makes the real report as GitHub Markdown.

- `index.html`: three sample PRs. The Combined layout is the approved one. The other layouts are for comparison.
- `comments.html`: the review comments of Loopview #161 and #164, with full labels.
- `scope.html`: the size of the sample PRs.

The pages hold data from 19 December 2026. Open them in a browser from this folder.

Test: `node --test docs/pr-report-design/comment-labels.test.mjs`.
