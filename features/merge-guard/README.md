# Merge guard

Agents must not merge a pull request outside the gate, and must not skip the local hooks. A repo with no branch protection relies on one agent rule: run `gate.py` before a merge. A probe showed the gap. A commit and a push with a hook-skip flag went through git. A bare merge command merged with no check. Code stops the mistake. A rule in a prompt does not.

## What

`merge_guard.py` is a `pre_tool_call` shell hook. It reads the command text and refuses:

- `gh pr merge`, in any position of the command.
- `gh api` on a `pulls/<n>/merge` path.
- `git commit` with `--no-verify`, or with a short flag cluster that holds `n` (`-n`, `-nm`).
- `git push` with `--no-verify`.

It permits the merge scripts, `merge_when_green.py` and `merge_pr.py`, run with python. They run the gate in their own process, and this hook does not see their child commands. Every other command passes at once.

The hook splits the line into simple commands at `;`, `&&`, `||`, `|`, `(`, `)` and newline. It parses `$( )`, backticks, `eval`, `sh -c` (and `bash -lc`) strings and quoted command lines (`env -S '...'`) the same way. Text in the value of `--body`, `--title` or `git commit -m` is data, so `git commit -m "note about the flag"` passes. A substitution inside that text is still parsed.

Each refusal names the permitted path. The agent gets the merge scripts for a merge, and the fix instruction for a hook skip. A payload that does not parse, or has unbalanced quotes, is refused. Exit 2 stops the call.

## Limits

This guard is a seatbelt against common agent mistakes. It is not a sandbox. An agent that tries to bypass it can do so. Known gaps:

- An alias or a shell function that hides `gh` or `git`.
- A script that calls the GitHub API, for example `python3 -c`, or a script that is not one of the two merge scripts. The hook reads the command, not the code it runs.
- A command built from variables or computed strings, for example `$x pr merge 5`.
- A wrapper with a value argument, for example `sudo -u user gh pr merge 5`.

The guard does not stop a merge on the server side. Branch protection does that.

## Test

Run: `python3 -m unittest discover features/merge-guard`. One table of command lines, each expected to refuse or pass, plus hook exit-code tests. `MERGE_GUARD_HOOK=<path>` runs the same table against another copy of the hook. `python3 features/merge-guard/merge_guard.py --selftest` checks the four refuse forms and the two merge scripts.

## Install (owner)

This change does not install the hook. The owner wires it after the change merges:

1. Keep the script in this checkout. Run `python3 features/merge-guard/merge_guard.py --selftest`.
2. Add a `pre_tool_call` entry to each profile config: `matcher: terminal`, command `python3 <checkout>/features/merge-guard/merge_guard.py`, fail_closed.
3. Add the same command line to the hook allowlist.
4. Check: `echo '{"tool_input":{"command":"gh pr merge 5"}}' | python3 <checkout>/features/merge-guard/merge_guard.py` exits 2.
