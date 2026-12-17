# Features

Each folder records one change to the agent runtime that the factory relies on. A record holds the problem, the change as a patch, the tests and their result, and the review. Use a record to apply the change again after an upstream update, or to check why the change exists.

- `verify-skill`: each repo has one skill that tells an agent how to run the real product and capture proof (#101).
- `offline-stop`: when the host has no network, the agent stops the turn and does not retry.
- `no-inline-scripts`: a shell hook blocks `python -c` and heredocs for workers and reviewers. The script goes to a file (#119).
- `acceptance-checklist`: a PR body needs one `Done:` or `Skipped:` line per acceptance item of its linked issue. A `Closes` PR fails on any `Skipped:` line.
- `child-no-execute-code`: subagents get no `execute_code`, so no child sends an approval prompt to the owner.
- `child-no-owner-prompt`: a subagent command that needs approval gets a deny by default, so no child sends an approval prompt to the owner.
- `merge-guard`: a shell hook refuses a merge outside the merge scripts (`gh pr merge`, a `pulls/<n>/merge` API call) and a hook skip (`--no-verify`).
