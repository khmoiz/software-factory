# No inline scripts

Worker and reviewer agents must not run inline code. The rule "no inline heredoc or python -c" was in every brief. Agents broke it 7 times on 2026-12-07 (#95, #117, #118, #114 worker, a #117 reviewer and more). Each break can raise an approval prompt for the owner (R27). A prompt rule fails. A tool rule holds.

## What

`no_inline_scripts.py` is a `pre_tool_call` shell hook. It is a guard against plausible slips, not a sandbox. It splits the line into simple commands (`|`, `;`, `&&`, `||`, `(`, `)`, newline) and parses `` `...` ``, `$(...)`, `eval`, `sh/bash/zsh -c` strings and quoted command lines (`env -S '...'`) the same way. It blocks:

- Any word whose basename matches `python[0-9.]*` (so `python-dateutil` is not python), at **any position** in the raw line with quotes, `$`, `(`, `)`, backticks, `{`, `}`, `;`, `|`, `&` and newlines blanked (so `"$(python3 -c '...')"` is caught), followed by a short-flag cluster with `c` (`-c`, `-Ic`, `-u -c`) before its script file. `-W` and `-X` take a value, so `-Wignore::DeprecationWarning` is not `-c`. No wrapper list: `timeout 30 python3 -c`, `uv run python3 -c`, `nohup`, `{ ...; }`, `then`, `do` are all caught.
- python in **command position** (after `VAR=x`, `env`, `sudo`, `command`, `exec`, `nice`, `time`, `xargs`) with no script file (stdin, `-`, `<`, `<<<`, pipe). `--version`, `-V`, `-h`, `--help` and `-m <module>` pass.
- Any unquoted heredoc (`<<`, `<<-`). A here-string `<<<` passes for other commands.

Python as an argument with no `-c` (`echo python3`, `which python3`, `command -v python3`) passes. Accepted false blocks: `echo python3 -c` and `git commit -m "... python3 -c ..."` are blocked; harmless and rare.

The block message tells the agent to write the script to `~/.hermes/cache/scratch/<name>.py` and run the file. Exit 2 stops the call. A payload that does not parse, or unbalanced quotes, is blocked. An empty command passes.

## Limits

- It reads the command text only. It does not see a `python -c` inside a called script.
- Nested substitutions (`$(a $(b))`) are not parsed inside each other.

## Test

Run: `python3 -m unittest discover -s features/no-inline-scripts -p 'test_*.py'`. One table of 92 command lines (round 3 and round 4 reviewer lists, backtick and `$( )` forms), each expected to block or pass, plus 3 hook exit-code tests. `NO_INLINE_HOOK=<path>` runs the table against another copy of the hook; on bef0671 18 rows fail, on dc5a3dd 12 rows fail.

## Install (owner, after merge)

This change does not install the hook. The orchestrator installs it after the PR merges:

1. Copy `features/no-inline-scripts/no_inline_scripts.py` to `~/.hermes/agent-hooks/no_inline_scripts.py`. Run `chmod +x` on it.
2. Wire the hook in the worker and reviewer profile configs (`profiles/<p>/config.yaml`). Attach it to `terminal` as `pre_tool_call`, fail closed.
3. Approve the command in `~/.hermes/shell-hooks-allowlist.json`.
4. Check: `echo '{"tool_input":{"command":"python3 -c 1"}}' | python3 ~/.hermes/agent-hooks/no_inline_scripts.py` exits 2.

## Review

Pending. Reviewer: reviewer brief in the PR.
