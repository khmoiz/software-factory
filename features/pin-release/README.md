# Pin release

Each repo under the baseline pins a factory release. No factory fix reaches its CI until the pins move.

## Why

- A factory pin sits in `uses:` lines and in `ref:` lines of checkout steps (triage.yml, pr-report.yml).
- Dependabot does not bump `ref:` lines, so the pins can split.

## How

- `pin_drift.py REPO`: lists every factory pin in `.github/workflows/*.yml`. Exits 1 and prints both shas when a repo has two different factory shas.
- `pin_drift.py REPO --bump --sha SHA --tag TAG [--dry-run]`: sets every factory pin to SHA and its comment to TAG.
- The bump also writes `pr-report.yml` again from `baseline/workflows/`. Its triggers live in that file, so a new sha alone does not bring them.
- A repo with no workflows folder keeps its pin in `.github/local-checks.toml`. The bump sets that pin too.
- `pin_drift.py baseline/projects.toml --repos`: prints the registered repos that run a release.
- `.github/workflows/pin-release.yml`: on a factory tag, bumps those repos and opens one PR per repo.

## Token

The bump PR edits workflow files in another repo. GITHUB_TOKEN cannot do that. The job needs the secret `FACTORY_BUMP_TOKEN`, a PAT with `workflow` scope. The factory repo had no secrets when this was written (`gh secret list` empty), so the live release is not set up.

## Test

`python3 -m unittest discover -s features/pin-release -p 'test_*.py'`.

Dry run on clones of loopview and monk (scratch copies, no push): 8 pins each at 5e76a05; the bump lists 8 files; the working tree stays clean.

Mixed-sha proof: one pin changed to d3e001c in a copy of loopview. The drift check exits 1 with both shas.

## Review

Pending. Reviewer: reviewer brief in the PR.
