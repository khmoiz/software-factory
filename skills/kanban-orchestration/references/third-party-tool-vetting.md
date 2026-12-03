# Vetting a third-party tool the owner names

Use when the owner pastes a repo link (browser agent, MCP server, skill pack, captcha helper) and asks to review or install it. The owner wants a security scan before every install, and a verdict table, not prose.

## 1. Read it without installing (one terminal call)
`web_extract` often returns nothing for GitHub; use `gh`:
```
gh api repos/OWNER/REPO --jq '{desc:.description,stars:.stargazers_count,license:.license.spdx_id,lang:.language,fork:.fork,created:.created_at,pushed:.pushed_at}'
gh api repos/OWNER/REPO/contributors --jq length
gh api repos/OWNER/REPO/readme --jq .content | base64 -d > $TMPDIR/readme.md
gh api 'repos/OWNER/REPO/git/trees/HEAD?recursive=1' --jq '[.tree[].path]|join(" ")'
gh api repos/OWNER/REPO/security-advisories --jq '.[]|[.ghsa_id,.severity,.summary]|@tsv'
```
Grep the readme for: captcha, stealth, proxy, cloud, api key, telemetry, install, `curl | sh`, paid/credits.

## 2. Classify before scanning further
- **README-only repo of a paid cloud service** (no code tree, no license): nothing to install. Say so; judge it as a vendor.
- **No license:** no right to use or modify by default. Recommend against installing; borrow ideas only.
- **1 contributor, few stars, weeks old:** borrow ideas or test assets, do not depend on it.
- **Browser extension:** read `manifest.json` permissions; `<all_urls>` plus scripting in a signed-in profile exposes every site.

## 3. Data-flow test (decides most verdicts)
Ask where the browser runs and what leaves the Mac. The owner's private data (form fields, resume, passwords) goes only to the providers the owner allows for it (read the project's rules file; paid subscriptions, never a free router). A cloud browser or residential proxy sends everything out, and changing IPs between sign-ins triggers account locks. A captcha token service that receives only the site key and page URL (or only the challenge image) keeps the rule. A tool that defaults to another model vendor needs an Anthropic-only setting in a wrapper.

## 4. Scan, then install pinned and isolated
- **Python:** build a scratch venv with `uv`, freeze it, run `uvx pip-audit -r freeze.txt --no-deps --disable-pip`. A vulnerable transitive pin (pillow) is fixed with a uv override (`override-dependencies` in `pyproject.toml`); re-import and re-audit to prove it. Give the tool its own venv so its dependencies cannot drift the project's.
- **npm:** `npm pack` and read `scripts` (postinstall). Install in the tool's own folder with `--save-exact --ignore-scripts`, run `npm audit` and `npm audit signatures`, and compare the binary's sha256 with the GitHub release asset `digest`. Do not run its own browser download; attach it to the project's Chrome over CDP.
- **Telemetry:** grep the package for posthog/telemetry; set the off switch (`ANONYMIZED_TELEMETRY=false`) in the wrapper.
- **Install location:** a project runner wrapper may `cd` into a subfolder before running npm. Call the pinned `npm` by path from the tool's own folder, then run `git diff --stat` on every manifest and lockfile; a stray dependency in the app's manifest gets pushed as if reviewed.
- Strip the Hermes `PYTHONPATH`/`PYTHONHOME` (`env -u`) for every venv build and audit.

## 5. Record and route
Write `docs/decisions/<date>-<topic>.md` with the scan table, where it lives, rules that still apply (protected rule lines, private-data route), and open items. Create one card for drift checks and a safe wrapper (Anthropic only, telemetry off, the apply browser's port only). Commit the pins after the pre-commit private-data check.

## 5a. Trial over refusal
The owner prefers to test promising tools, not to skip them on a desk review. When several tools compete for one job, create one deep-dive card per tool that runs in parallel (own install folder, own decision doc, its own git-ignored profile folder), each answering fixed questions with measured numbers and a verdict (adopt / fallback / reject). Put a shared test-bed card first (for captchas: local pages with the vendors' public test keys and home-made challenges with known answers) and make the trials its children. Prefer free, self-hosted tools; a paid service is a fallback the owner approves by name.

## 6. Reply shape
One table, one column per tool: license and maturity, prevention, solving or core feature, data leaving the Mac, fit. Then the recommendation, the ideas worth borrowing, the next card, and any rule line that needs the owner's one-time yes. Say plainly when one candidate beats an earlier recommendation.

## Captcha planning for bulk applying
Order by cost: (1) prevention: real installed Chrome launched by the project and attached over CDP (no webdriver flag), a profile signed in to the dedicated Gmail, human pace, stable home IP, caps; (2) log every captcha by platform and measure the rate on the first ~50 submits; (3) park the job, batch captchas for the owner in a "Needs you" queue, resume automatically after the solve; (4) automatic solving: free local tools first (Whisper on the audio challenge, local OCR or vision, open-source solvers, a stealth tool's built-in solver), a paid token service only with the owner's approval; none of them may receive form data, cookies or credentials, and solver answers stay out of logs and screenshots. This needs the rule line that forbids solving changed first. Test solvers first on local captcha test pages, then on real application pages of the lowest-fit jobs (never a shortlisted job or a company that has one; test data only; no final submit, no account, no sign-in, no upload; a few loads per company per day), recording per page the captcha type, when it appeared (load, field, submit) and the solve result. State in the card comment that this scope replaces the card's "local pages only" rule, or the worker blocks on the conflict. Form reading alone shows a low captcha rate; sign-up and submit are where they appear.
