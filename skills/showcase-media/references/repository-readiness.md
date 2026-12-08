# Repository readiness for a portfolio showcase

## 1. Inspect before extracting

Read the manifest, README, entry points, data loaders, tests and Git status. Find external file includes, relative paths into the parent repo, ignored evidence tests, local export commands, and runtime writes. A folder that builds in a monorepo can still fail as a standalone project.

For a split with history, use a disposable clone and `git subtree split -P <folder> -b split`, then import that branch into a new local repository. Leave the original working tree and history unchanged. Verify the extracted files and commit count. Never assume that committed files include current uncommitted work.

## 2. Make the first run work

Add the smallest demo path that uses embedded, invented fixtures. Populate every advertised page. Label demo numbers as invented, and keep timestamps fresh enough that stale-data warnings do not obscure the demo. Inspect each page through a real TTY, for example:

```sh
tmux -L showcase new-session -d -x 120 -y 34 './target/release/app --demo'
tmux -L showcase send-keys 1
tmux -L showcase capture-pane -p
tmux -L showcase kill-server
```

Check demo filesystem safety, error handling and conflicting CLI options. Do not treat a fixed shared temp-directory write as safe without review.

Move required test inputs into fixtures. Remove obsolete evidence exporters that depend on private paths, but preserve their assertions when they test real behavior. Keep generated logs and build output out of Git.

## 3. Prove portability

Document prerequisites, install and demo commands for Windows, macOS and Linux. Use platform path APIs, not shell commands or home-directory assumptions. Add a CI matrix for the supported systems and run format, lint and tests. Verify an installed binary from outside the source checkout. A native macOS run plus Windows CI proves different things: report both accurately.

Do not invent a minimum Rust version. Use a tested version or verify the minimum against the locked dependency graph. A recent stable toolchain requirement is more honest than an untested MSRV.

## 4. Prepare the showcase

README order: one-line purpose, real demo, install and first run, use cases, pages/keys, architecture and data flow, own-data setup, limits, future work, development checks, license. The diagram must distinguish this repo from external systems. Disclose project-specific pages and missing adapters rather than presenting them as general-purpose features.

For terminal media, use VHS with the built binary and demo data. Hide shell setup, keep the subject large, and allow dwell time. Check the final GIF/video at README width. Keep the reproducible tape in the repo. Store large binaries as release assets or attachments rather than bloating normal Git history.

Useful primary guides:
- https://ratatui.rs/recipes/apps/release-your-app/
- https://ratatui.rs/recipes/apps/submitting-to-the-showcase/
- https://github.com/charmbracelet/vhs
- https://docs.github.com/en/get-started/using-git/splitting-a-subfolder-out-into-a-new-repository

## 5. Privacy and release gate

Get license and visibility decisions before upload. Confirm skipped form answers when the owner corrects them; do not assume the skipped value overrides their correction.

Scan current files and all history that will be pushed, including commit messages and author/committer metadata. Check credentials, private/public keys, personal emails, home paths and internal task references. Inspect media for private names and contacts. Distinguish invented fixture identifiers from real internal records.

If preserving history, perform approved email/message rewrites only in the new repo after the working tree is clean. Compare the tree before and after to prove that a metadata-only rewrite did not change code. Ensure backup refs and tags containing unsanitized history are not pushed. Re-scan the exact refs to publish. Never claim complete absence of secrets from a limited pattern scan.

Push private first. Verify the remote SHA and visibility with GitHub, then read the exact-head CI results. Review the final code and docs before calling the repo release-ready. Record the work and checks in the project's task log. Report what remains untested and keep public release under owner control.
