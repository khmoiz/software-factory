# agent-review-gate

Review tooling for pull requests: severity triage, a sticky PR status report, and checks that help reviewers.

## Tools

- `agent-review-gate/scripts/triage.py`: maps changed paths to a review level (S0 to S4) and can set a `sev:S*` label.
- `agent-review-gate/scripts/pr_report.py`: builds one sticky status comment from data already on the PR.
- `agent-review-gate/scripts/heatmap.py`: ranks the changed files a reviewer should read first.
- `agent-review-gate/scripts/visual_qa.py`: diffs terminal screenshots of a base and a head build, cell by cell.
- `agent-review-gate/scripts/corner_check.py`: checks banner frame corners in a terminal screenshot for gaps.
- `.github/workflows/secrets.yml`: secret scan with gitleaks and trufflehog (both free, both fail on a finding).
- `agent-review-gate/templates/reviewer-brief.md`: brief for a reviewer agent.

## Use in a repo

1. Copy `agent-review-gate/examples/review-rules.toml` to `.github/review-rules.toml` and set the paths for your levels.
2. Copy `agent-review-gate/examples/workflows/triage.yml`, `pr-report.yml` and `secrets.yml` to `.github/workflows/`.
3. Pin the gate. Set `ref:` in each workflow to a release tag (the examples use `v0.2.0`) or, better, its full commit sha.
4. A pin change is a reviewed PR.

## Trust model

- Scripts come from the pinned gate tag, never from the PR.
- Rules come from the PR's base branch, never from the PR.
- Workflows use `pull_request`, not `pull_request_target`. Fork PRs skip the label write.
- The PR's file list and comments come from the GitHub API. The scripts never run text from them.

## Local use

```sh
python3 agent-review-gate/scripts/triage.py 12 --repo OWNER/NAME --rules .github/review-rules.toml
python3 -m unittest discover agent-review-gate/scripts/tests
```

Python 3.11 or later. Standard library only, except `heatmap.py`, `visual_qa.py` and `corner_check.py`, which need Pillow.

## License

MIT. See `LICENSE`.
