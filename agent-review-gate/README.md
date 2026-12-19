# agent-review-gate

Review tooling for pull requests: severity triage, a sticky PR status report, and checks that help reviewers.

## Tools

- `agent-review-gate/scripts/triage.py`: maps changed paths to a review level (S0 to S4) and can set a `sev:S*` label.
  Optional `[small_diff]`: a PR with at most `max_lines` (default 10) changed lines takes only its `reviewers` (default security and alignment); the level still sets QA.
  Optional `[size]`: the gate refuses a PR with more than `code_lines` (default 3500) changed lines of code, more than `commits` (default 30) commits, a merge of a branch other than the base, more than one ticket, or both code and `content` paths (default none). Lock files and content lines do not count; an override does not skip it.
  A PR that changes the rules file, `triage.py` or `local-checks.toml` is never small.
- `agent-review-gate/scripts/pr_report.py`: builds one sticky status comment from data already on the PR.
- `agent-review-gate/scripts/heatmap.py`: ranks the changed files a reviewer should read first.
- `agent-review-gate/scripts/visual_qa.py`: diffs terminal screenshots of a base and a head build, cell by cell.
- `agent-review-gate/scripts/corner_check.py`: checks banner frame corners in a terminal screenshot for gaps.
- `.github/workflows/secrets.yml`: secret scan with gitleaks and trufflehog (both free, both fail on a finding).
- `agent-review-gate/templates/reviewer-brief.md`: brief for a reviewer agent.

## Use in a repo

1. Copy `agent-review-gate/examples/review-rules.toml` to `.github/review-rules.toml` and set the paths for your levels.
2. Run `baseline/scripts/adopt.py`. It copies every workflow in `baseline/workflows/` to `.github/workflows/`.
3. Pin the gate to the full commit sha of a release, with the tag in a comment (`@<sha>  # v0.8.0`). Never pin to a tag alone.
4. A pin change is a reviewed PR.

## Review gate

`agent-review-gate/scripts/gate.py` decides if one PR may merge. It reads GitHub data only.

- Exit 0 only when every required role's latest verdict is PASS. Every other check on the head sha must be success, neutral or skipped. Each `--require-status` context must be `success`.
- The gate ignores its own `review-gate` check and the `report` and `label` jobs.
- Otherwise it exits 1 and prints one line per unmet condition. A role at round 3 with CHANGES prints `round cap: orchestrator decides`.
- The reusable workflow is `.github/workflows/reusable-review-gate.yml`. It runs `gate.py --roles-only` (reviewer verdicts only) and posts the result as the commit status `review-gate` on the PR head sha. The required context is `review-gate`. The rules come from the PR base sha. The code comes from the pinned factory sha.
- Fork PRs: the `pull_request` token is read-only, so the status lands on the next trusted comment. Any comment (for example `Orchestrator: recheck`) reruns the gate.
- The orchestrator merges only with the full gate: `python3 gate.py <pr> --repo OWNER/NAME --rules .github/review-rules.toml --require-status local/checks && gh pr merge <pr>`.

Run the gate by hand: `python3 agent-review-gate/scripts/gate.py 12 --repo OWNER/NAME --rules .github/review-rules.toml --json`.

Verdict record: each gate run appends one JSON line to `$FACTORY_VERDICTS`, or to `~/.local/state/software-factory/verdicts.jsonl` when that is unset. The line holds the repo, PR, head sha, round per role, role verdicts (`PASS`, `CHANGES` or `missing`) and the UTC time. Its `fixes_pr` is N of the body's `Fixes-PR: #N` line, or `null`. `gate.py --backfill OWNER/NAME` writes the same lines for the merged PRs of a repo, once, from their comments, and prints the first-pass count. The shape is `agent-review-gate/schemas/verdict-record.schema.json`. loopview reads this file offline, pinned to a factory version, and must validate each line against that schema. A failed write prints one warning and never fails the gate.

Migration: a record written before `first_pass` existed is replaced by the next `--backfill` run. The file is rewritten atomically. Records that already have `first_pass` stay.

## Reviewer brief drift

`agent-review-gate/templates/reviewer-brief.md` in software-factory is the only source. The live skill copy is written from it, never edited by hand.

- Check: `python3 <factory>/agent-review-gate/scripts/brief_drift.py --live <live copy>`. Exit 0 when equal. Exit 1 and the first different line otherwise.
- Sync (the orchestrator, after merge): `python3 <factory>/agent-review-gate/scripts/brief_drift.py --write --live <live copy>`.
- Consumers (loopview, monk and other repos) do not keep a copy. They run the check from the factory checkout at their pinned sha, with `<factory>` set to that checkout (`gh api repos/khmoiz/software-factory/contents/...?ref=<sha>` or a clone at the tag).

## Repo review instructions

A repo can give its own review rules to the reviewers. Put them in `.github/reviewer-brief.md` at the repo root.

- `scripts/fill_briefs.py` reads the file from the PR's base branch on GitHub, not from the PR head, and adds it to each brief, under "Repo instructions". A PR cannot change the rules its own reviewers get. No file on the base branch: no part.
- `scripts/fill_briefs.py` puts the text before the verdict format, quoted as data. The text cannot change the verdict format or the roles.
- `scripts/fill_briefs.py` uses the first 4000 characters. The brief says when it cuts the text.
- No file: the brief is the same as before.

## Private repos without Actions

Use this path when Actions cannot run in a private repo, for example when the account has no minutes. The workflow callers are then not needed.

The orchestrator posts the report after each review round:

```sh
python3 agent-review-gate/scripts/pr_report.py <pr> --repo OWNER/NAME --rules .github/review-rules.toml --post
```

- The command creates or updates the sticky `<!-- pr-report -->` comment on the PR.
- The command needs a token with write access to the PR. Use `gh auth login` or set `GH_TOKEN`.
- Run the command again after each review round. It edits the sticky comment, so the PR keeps one report.

## What the report shows

A script builds the report from GitHub data. It calls no model. The same data gives the same report.

- The next action and who does it, for an open, failed, overridden, merged or closed PR.
- Each required review: pass, stale, skipped by an override, or not run. Each round has a link to its comment.
- Each blocker with its reported fix. The report keeps the fix that the worker reports apart from the later PASS of the same role.
- The changed lines of each file, with its share, a bar and a link to the diff. The risk level is a separate value.
- The checks of the head commit, with commit statuses such as `local/checks`.

The report writes the old labels `B:`, `F:` and `X:` in full. `B2:` reads `Blocker 2:`. The source comments stay as they are.

The report runs again when a PR opens, changes, closes, gets a comment or finishes a named workflow. `baseline/workflows/pr-report.yml` holds the names.

## Trust model

- Scripts come from the pinned gate tag, never from the PR.
- Rules come from the PR's base branch, never from the PR.
- Workflows use `pull_request`, not `pull_request_target`. Fork PRs skip the label write.
- The PR's file list and comments come from the GitHub API. The scripts never run text from them.

## Recursive-delete guard limits

`agent-review-gate/scripts/no_recursive_delete.py` is a seatbelt against common recursive deletes by agents. It is not a sandbox.

- Known gaps: a `;` inside quotes can split a command in the wrong place; commands built from variables or computed strings can be missed, and such commands may also over-block (any `rm` argument containing `$` or a backtick is blocked, so `rm "$f"` is blocked too: its value may be a flag); code in other languages (perl, node, ruby) is not checked; encoded text piped into a shell (for example base64 output) is not decoded.
- Any new bypass goes to a new issue, with the exact command that passed.

## GitHub post lint hook

`agent-review-gate/scripts/gh_body_lint.py` blocks `gh issue|pr create|comment|edit` and `gh release create|edit`, `gh pr review` and `gh api` body fields when the body has a hard ste-lint finding or a local path (`/Users/<x>/`, `/home/<x>/`). The block message gives one line per finding (`file:line rule`). Other commands pass at once.

Rule: write the body file in one command, then post it in its own command. A body from stdin, a missing file or a file written in the same command is blocked.

Owner wiring (guard G17, the same steps as the delete guard):

1. Keep the script in this checkout. It loads `baseline/hooks/ste-lint.py` from the same checkout.
2. Add a `pre_tool_call` entry to each profile config: `matcher: terminal`, command `python3 <checkout>/agent-review-gate/scripts/gh_body_lint.py`, fail_closed.
3. Add the same command line to the hook allowlist.
4. Run `python3 agent-review-gate/scripts/gh_body_lint.py --selftest`.

The `pr-body` workflow runs the same check on each PR body. Add `pr-body / pr-body` to the required checks.

## Local use

```sh
python3 agent-review-gate/scripts/triage.py 12 --repo OWNER/NAME --rules .github/review-rules.toml
python3 -m unittest discover agent-review-gate/scripts/tests
```

Python 3.11 or later. Standard library only, except `heatmap.py`, `visual_qa.py` and `corner_check.py`, which need Pillow.

## Test sandbox

Every test class derives from `SandboxTestCase` (`scripts/tests/sandbox.py`). Its setUp points `HOME`, `XDG_STATE_HOME`, `XDG_CONFIG_HOME`, `XDG_CACHE_HOME` and every `FACTORY_*` variable into a fresh temp folder, so no test writes real user state. Subprocesses get the same environment through `sandbox_env()`. Repos that adopt software-factory follow the same rule. In Rust tests, set `HOME` to a temp dir for every `Command`. The guard test `test_sandbox.py` checks that writes to `~` land in the sandbox.

## License

MIT. See `LICENSE`.
