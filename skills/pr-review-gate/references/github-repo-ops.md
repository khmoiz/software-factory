# GitHub repo operations: CI cost, protection, going public, repo tooling

## CI minutes and runs
- GitHub Actions is free only on public repos. A private repo gets 2,000 min/month and stops jobs at the $0 limit ("recent account payments have failed or your spending limit"); macOS counts 10x, Windows 2x. This is a quota, not a code failure: say so on the PR and hold the merge.
- Workflow shape (trunk): triggers `pull_request` (branches main, `release/**`), `push` (branches main, `release/**`; tags `v*`) and `workflow_dispatch`, so a feature-branch push does not run twice. OS matrix: all three for manual runs, tags and `release/*`, Linux otherwise: `${{ (github.event_name == 'workflow_dispatch' || startsWith(github.ref, 'refs/tags/v') || startsWith(github.base_ref, 'release/') || startsWith(github.ref, 'refs/heads/release/')) && fromJSON('[...three...]') || fromJSON('["ubuntu-latest"]') }}`. Add `concurrency: {group: ci-${{ github.ref }}, cancel-in-progress: true}`. Validate edited workflow YAML before commit (`ruby -ryaml -e 'YAML.load_file("f.yml")'` works without PyYAML).
- With `cancel-in-progress`, a re-run can show as `cancelled` on the PR; re-run that run, do not read it as a failure.

## Branch protection (public repos, or paid plans)
Private repo on the free plan returns 403; enforce by convention until public. Then per branch (job names as `gh pr checks` prints them; `main` lists every OS job, `dev` only Linux):
```
printf '{"required_status_checks":{"strict":false,"contexts":["check (ubuntu-latest)"]},"enforce_admins":false,"required_pull_request_reviews":{"required_approving_review_count":0},"restrictions":null,"allow_force_pushes":false,"allow_deletions":false}' | gh api -X PUT repos/O/R/branches/dev/protection --input -
```
Zero approvals because one account cannot approve its own PR; required checks stop a merge on pending CI.

## Secret scanning (owner rule: strict, API keys must raise a flag and fail)
1. Every repo, at creation: secret scanning, push protection and Dependabot on:
   `gh api -X PATCH repos/O/R --input - <<< '{"security_and_analysis":{"secret_scanning":{"status":"enabled"},"secret_scanning_push_protection":{"status":"enabled"}}}'` and `gh api -X PUT repos/O/R/vulnerability-alerts; gh api -X PUT repos/O/R/automated-security-fixes`. Read the response: non-provider patterns and validity checks stay `disabled` without GitHub Advanced Security (paid); tell the owner, do not claim them.
2. CI job `secrets` (required check): gitleaks pinned release, tarball checksum verified, `fetch-depth: 0`, `gitleaks git --no-banner --redact --config gitleaks.toml --exit-code 1 .` over full history.
3. `gitleaks.toml` = `[extend] useDefault = true` plus custom rules, because the defaults miss some key shapes (a fake OpenAI `sk-proj-` key passed): `sk-(proj|svcacct|admin)-...`, plain `sk-[A-Za-z0-9]{32,}`, and `api_key|secret|token|password = <20+ chars>`.
4. Canary test: generate fake keys of each type (Anthropic, OpenAI, GitHub, AWS, generic `API_KEY=`) AT TEST TIME in a temp dir and assert the scan exits 1 for each. Never commit key-shaped fixtures: push protection blocks the push.
5. Pre-commit hook: `gitleaks git --pre-commit --staged --config <gitleaks.toml>`; any finding blocks the commit.
6. Probe the scanner yourself before trusting it: `gitleaks dir --no-banner -f json -r - <file>` per fake key prints the matched RuleID, empty list = missed.

## Going public
1. Scan every commit on every ref: `git log --all -p > h.patch`, `detect-secrets scan h.patch`, grep for emails and absolute home-directory paths. Cargo.lock checksums are the usual hex false positives.
2. Post the result on the go-public ticket. The owner decides the flip (an explicit "make it public" is the go-ahead): `gh repo edit O/R --visibility public --accept-visibility-change-consequences`.
3. Re-run the CI runs that failed on quota (`gh run rerun <id>`).
4. Prove install from a clean folder: `cargo install --git <url> --tag <v> --root <scratch>`, then the tool's `--demo --check`; check the CI badge logged out (`curl -s .../badge.svg | grep -o passing`).
5. Turn on branch protection (above).

## Owner-only GitHub UI items
Social preview image upload and the visibility flip have no API: mark them "owner" in the ticket. When the owner asks what one is, answer in two lines: what it is, the exact Settings path and file.

## Repo tooling (PR visualizers, dashboards, reports)
- Owner rule: the review/loop tooling (triage, PR report, heat map, visual QA, reviewer brief, secret-scan config) lives in its own PUBLIC repo, not mixed with product code. A product repo keeps only its rules file (data) and thin caller workflows that check out the tooling repo at a pinned tag into `gate/` (`actions/checkout` with `repository:`, `ref:`, `path: gate`, `persist-credentials: false`) and pass `--rules .github/review-rules.toml`. Public so public callers need no token. Moving the pin is a top-severity PR. Scripts take `--rules` and `--repo` (default `GITHUB_REPOSITORY`), never a hard-coded repo name.
- Research existing tools first and present them grouped by what they show (code shape vs PR status), with a recommendation, then let the owner pick.
- Owner preference: no hosted services or live-preview apps; static reports built only from data already in the PR (comments, checks, files), runnable both locally and as a Linux-only Action.
- Action rules: `pull_request` / `issue_comment` / `check_suite` triggers only (never `pull_request_target`), minimal permissions, PR number via env and checked as digits, `gh api` via argv, comment text only quoted with backticks, `@` and the sticky marker neutralised.
- `issue_comment` and `check_suite` workflows run the workflow file from the DEFAULT branch (`main`). A new comment-triggered workflow merged into `dev` does nothing on comments until the next release reaches `main`; say so when closing the ticket.
