# No inline scripts

Worker and reviewer agents must not run inline code. The rule "no inline heredoc or python -c" was in every brief. Agents broke it 7 times on 2026-12-07 (#95, #117, #118, #114 worker, a #117 reviewer and more). Each break can raise an approval prompt for the owner (R27). A prompt rule fails. A tool rule holds.

## What

`no_inline_scripts.py` is a `pre_tool_call` shell hook. It blocks:

- `python -c`, `python3 -c`, `python3.12 -c`. Flags before `-c` are allowed, for example `python3 -u -c`.
- Any heredoc (`<<`).

The block message tells the agent to write the script to `~/.hermes/cache/scratch/<name>.py` and run the file. Allowed: `python3 file.py`, `cat <file`, `git log --format='<%an>'`.

Exit 2 stops the call. A payload that does not parse is blocked. The hook fails closed.

## Limits

- The regex reads the command text only. It does not see a `python -c` inside a called script.
- `<<` is blocked everywhere in a command, including a here-string (`<<<`) and text inside quotes. Over-blocking is the chosen trade-off.

## Test

Run: `python3 -m unittest discover -s features/no-inline-scripts -p 'test_*.py'`. It runs 5 tests.

- Blocked forms: 9 cases (`python3 -c 1`, `python3.12 -c`, `python3 -u -c`, `python3 -c"..."`, `cd x && python3 -c`, heredocs).
- Allowed forms: 6 cases (`python3 file.py`, `cat <file`, `git log --format='<%an>'`).
- Hook exit codes: block exits 2 with the scratch message. A script file exits 0. Invalid JSON exits 2.

Before `no_inline_scripts.py` existed, the test run gave 1 error on import. This is the fail on main.

## Install (owner, after merge)

This change does not install the hook. The orchestrator installs it after the PR merges:

1. Copy `features/no-inline-scripts/no_inline_scripts.py` to `~/.hermes/agent-hooks/no_inline_scripts.py`. Run `chmod +x` on it.
2. Wire the hook in the worker and reviewer profile configs (`profiles/<p>/config.yaml`). Attach it to `terminal` as `pre_tool_call`, fail closed.
3. Approve the command in `~/.hermes/shell-hooks-allowlist.json`.
4. Check: `echo '{"tool_input":{"command":"python3 -c 1"}}' | python3 ~/.hermes/agent-hooks/no_inline_scripts.py` exits 2.

## Review

Pending. Reviewer: reviewer brief in the PR.
