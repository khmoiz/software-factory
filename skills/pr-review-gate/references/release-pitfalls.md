# Release pitfalls

- A guard blocks shell writes (`cat >> ...`, redirects) to `.github/settings.yml` in worker runs, and a background worker has no approval channel. Have the orchestrator add the protection block with the patch tool, then let the worker continue.
- Do not trust a worker's test total. Sum it yourself: `cargo test --locked --no-fail-fast 2>&1 | grep '^test result' | awk '{p+=$4; f+=$6} END {print p, f, NR}'`. One release worker reported 278 when the real total was 623.
- Release notes live outside the repo, so reviewers see them only through the brief. Alignment must check that no same-source figure (for example Codex parse against `tokens_used`) is called "accuracy".
- Reuse the last release script (`release_lv_0XY0.sh` in scratch) by sed-replacing version, PR, head and run ids. Drop version-specific lines such as issue closes. It stops before the tag if CI on the exact merge commit fails.
- Windows CI runs Git for Windows, so `ps` is the MSYS tool and its ids are not Windows pids. Code that reads `ps` must not trust it on Windows.
- Consumers pin the factory to a release sha with the tag in a comment (`@<sha>  # vX.Y.Z`); a `# main-<sha>` comment fails the drift job. Cut a tag before bumping consumers.
- A factory release that changes a reusable workflow's permissions (a new `issues: read`) breaks every consumer whose caller job lacks it (`startup_failure`, the check never runs). List required caller changes in a "Consumers must change" section of the release notes, and make the bump PR add them at JOB level only.
- A consumer bump must move every factory ref under `.github/`, not only workflows: `local-checks.toml` `factory_ref` is easy to miss. Grep all of `.github/` for the old sha before review.
- A new upstream advisory can make cargo-deny in the pre-push hook block every push in a repo. Bump the exact pin to the patched version in the PR that is blocked, say so in the body, run `cargo deny check advisories` and the tests, and confirm the code does not use the affected API.
- If the merge commit fails CI before the tag, fix on main in a small PR and include the fix in the same unpublished version. Then rerun the CI, secret-scan and tag steps on the new merge commit.
