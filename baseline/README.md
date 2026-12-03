# Environment baseline

This folder defines the baseline that one system applies to all repos.
Each repo owns its own env values. This folder owns the system.

## Files

- `templates/mise.toml`: exact tool versions for the repo. Copy it to the repo root.
- `templates/dependabot.yml`: Dependabot config. Copy it to `.github/dependabot.yml`.
- `templates/settings.yml`: branch protection for `main` and security switches. Copy it to `.github/settings.yml`. The Settings app reads it.
- `workflows/*.yml`: caller workflows. Each calls one reusable workflow from this repo, pinned by commit sha.
- `scripts/adopt.py`: opens one adoption PR in a target repo.
- `scripts/status.py`: prints one status row per registered repo.
- `projects.toml`: registry of repos. One entry for each repo.

The reusable workflows live in `.github/workflows/reusable-*.yml`. GitHub calls a workflow from another repo only from that folder.

- `reusable-secrets.yml`: gitleaks and trufflehog. Trufflehog reports verified and unknown results.
- `reusable-dependency-review.yml`: fails a pull request that adds a high severity advisory.
- `reusable-scorecard.yml`: OpenSSF Scorecard. Uploads SARIF to the Security tab.
- `reusable-drift.yml`: installs the mise tools, runs actionlint, and fails on any action without a sha pin.

## How a repo adopts the baseline

1. Add the repo to `projects.toml` in a PR.
2. Run `python3 baseline/scripts/adopt.py owner/repo --dry-run` to list the files.
3. Run `python3 baseline/scripts/adopt.py owner/repo`. It opens one PR on branch `chore/adopt-baseline`.
4. Review and merge that PR in the target repo. The script never pushes to `main`.

Existing files in the target repo are not overwritten. Resolve them by hand.

## How a pin moves

- An action or tool pin moves through a Dependabot PR. Review it and merge it.
- A reviewed PR can also change a pin in this repo. Callers pick up the new sha in their next adoption PR or Dependabot PR.
- Never move a pin to a branch name or a tag alone. Use the full commit sha and keep the tag in a comment.

## Checks

- Unit tests: `python3 -m unittest discover baseline/scripts/tests`
- Workflow lint: `actionlint .github/workflows/*.yml baseline/workflows/*.yml`
- Writing check: `python3 /Users/gahmak/.hermes/skills/creative/asd-ste100/scripts/ste-lint.py baseline/README.md`
