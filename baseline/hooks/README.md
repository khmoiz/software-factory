# Local check hooks

Git hooks that run a repo's checks on the owner's machine. The same checks run in CI, at the tool versions in `mise.toml`.

## Files

- `run_checks.py`: runs the checks for one stage. Stdlib only.
- `install.py`: writes the `pre-commit` and `pre-push` hooks into the git common dir.
- `checks.toml`: example check list for a Rust repo.
- `checks-ste.toml`: example check for staged Markdown, using `ste-lint.py` (ASD-STE100 structural rules. MIT, from the `asd-ste100` skill by Dustin Yuchen Teng). Stdlib only.
- `ste-lint.py`: the linter. `--selftest` runs its built-in checks. Hard findings exit 1. It skips blockquotes, fenced code, and text between `<!-- ste:off -->` and `<!-- ste:on -->` (copied or scraped text).
- `tests/`: unit tests. No network.

## Install

In each repo, from any worktree, pin the factory version (a tag or a full sha):

```sh
python3 baseline/hooks/install.py --ref v1.0
```

Without `--ref`, the pin is read from `factory_ref` in `.github/local-checks.toml`:

```toml
factory_ref = "<40-hex sha>"
```

`--ref` takes a tag or branch (resolved with `git ls-remote`) or a 40-hex sha (used as is). The installer fetches that sha once into `~/.cache/software-factory/<sha>/`, and each hook stub calls `python3 ~/.cache/software-factory/<sha>/baseline/hooks/run_checks.py <stage>`. The stub's comment records the ref and sha. A pin change is a reviewed PR in the repo, because it changes which code runs on every push.

Hooks go in `core.hooksPath` when the repo sets it. A relative `core.hooksPath` starts at the worktree top. Without it, hooks go in the common git dir, so all worktrees share them. The installer keeps a hook that is not a local-checks stub. Rerun with `--force` to replace it.

Each repo keeps its check list in `.github/local-checks.toml`. Copy `checks.toml` as a start. Each check has `name`, `run` (an argv list, no shell), `paths` (globs), and `stage` (`pre-commit` or `pre-push`). In `run`, `{files}` expands to the matched files that still exist, and `{factory}` to the factory checkout root. A check with `{files}` and no existing matched file is skipped.

## What runs when

- **pre-commit**: the checks of stage `pre-commit` whose `paths` match the staged files.
- **pre-push**: the checks of stage `pre-push` whose `paths` match the files between the pushed remote sha and the pushed local sha. For a new branch (no remote sha), the base is the merge-base with the remote's default branch.
- **Severity**: if the repo has `.github/review-rules.toml`, pre-push asks the gate's `triage.py --base` for the level. At S3 or S4 the run covers every check of the stage, whatever the paths. Below that, a check with `min_level` also runs when the level is at or above it (for example tests at S1, render tests at S2). If triage fails, the run covers every check. Pre-commit does not run triage, because triage reads a branch diff, not the index. Pre-commit uses paths only.
- **Result**: one line per check (`PASS` or `FAIL`, with seconds). The hook exits non-zero when any check fails.
- **Status**: after a pre-push run, the hook posts commit status `local/checks` on the pushed sha. The description is `<n> passed, <m> failed`. If `gh` is missing or not logged in, the hook prints a line and exits non-zero.

## Why the `local/checks` status

The owner's repos are on the free plan. Private repos on the free plan have no branch protection, so GitHub cannot require checks before a merge. Commit statuses do work on free private repos. The merge gate reads `local/checks` and CI. It merges only when both are green on the head sha.

`git push --no-verify` skips the hook. Then no `local/checks` status exists for the sha, and the merge gate blocks the merge. Skipping the hooks therefore cannot put work on main.

## Checks

- Unit tests: `python3 -m unittest discover baseline/hooks/tests`
- Writing check: `python3 baseline/hooks/ste-lint.py baseline/hooks/README.md`
