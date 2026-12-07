# Pin release

Loopview and monk pin software-factory v0.11.1. No factory fix reaches their CI until the pins move.

## Why

- A factory pin sits in `uses:` lines and in `ref:` lines of checkout steps (triage.yml, pr-report.yml).
- Dependabot does not bump `ref:` lines, so the pins can split.

## How

- `pin_drift.py REPO`: lists every factory pin in `.github/workflows/*.yml`. Exits 1 and prints both shas when a repo has two different factory shas.
- `pin_drift.py REPO --bump --sha SHA --tag TAG [--dry-run]`: sets every factory pin to SHA and its comment to TAG.
- `.github/workflows/pin-release.yml`: on a factory tag, bumps loopview and monk and opens one PR per repo.

## Token

The bump PR edits workflow files in another repo. GITHUB_TOKEN cannot do that. The job needs the secret `FACTORY_BUMP_TOKEN`, a PAT with `workflow` scope. The factory repo had no secrets when this was written (`gh secret list` empty), so the live release is not set up.

## Test

`python3 -m unittest discover -s features/pin-release -p 'test_*.py'`: 5 tests. They fail before `pin_drift.py` exists (1 error on import).

Dry run on clones of loopview and monk (scratch copies, no push): 8 pins each at 5e76a05; the bump lists 8 files; the working tree stays clean.

Mixed-sha proof: one pin changed to d3e001c in a copy of loopview. The drift check exits 1 with both shas.

## Review

Pending. Reviewer: reviewer brief in the PR.
