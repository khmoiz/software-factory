---
name: verify-<repo>
description: Use when you must prove a <repo> change works. Run, capture proof.
---

# verify-<repo>

Run the real product on synthetic input and capture proof. Use this skill for the run-proof rule in the reviewer brief.

Rules: keep all input and output under a scratch dir (`S=~/.hermes/cache/scratch/verify-<repo>-<tag>`). Point `HOME` and every `FACTORY_*` variable into `$S`. Never read or write the real user state. Use synthetic fixtures only.

## 1. Launch

Build or find the binary. Give the exact command.

## 2. Health test

One fast command that shows the product starts (for example `--version` or `--help`). If it fails, stop: the setup is wrong, not the change.

## 3. Drive

For each feature row below, run the "Agent drives it" command with the fixture in its oldest input shape.

## 4. Evidence

Save each output (text, JSON, a capture) under `$S`. A "Checked:" line names the command and the proof you saw. Reading the code is not a check.

## 5. Cleanup

Stop only what you launched (tmux sessions, servers, watchers). Use `trash` on `$S` when you are done. Never use recursive `rm`.

## Feature map

One row per feature. The source path is relative to the repo root. `features/verify-skill/verify_drift.py` in software-factory fails when a source path is gone.

| Feature | User reaches it | Agent drives it (exact command) | Proof (observable state) | Oldest input shape | Fixture | Source path |
|---|---|---|---|---|---|---|
| <feature> | <keys or flags> | `<command>` | <what you see> | <old schema or empty file> | <fixture path or build step> | `<src/file>` |
