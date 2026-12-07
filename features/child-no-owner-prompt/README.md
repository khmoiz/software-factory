# Child agents send no approval prompt to the owner

## Problem
A subagent (delegate_task child) can run a terminal command that needs approval. In the CLI, the child gets an automatic deny. In a gateway session, the approval goes to the per-session queue. So the owner gets an approval prompt from a child. The owner does not want prompts from children. The `child-no-execute-code` record closed the `execute_code` route. This record closes the terminal route.

## Change
`tools/approval.py`, function `_human_decision`: before the gateway queue, if the caller is a delegated child (`is_delegated_child_process_context()`), use the delegation setting. The default is deny. `delegation.subagent_auto_approve: true` approves the command one time. This is the same rule as the CLI child path. The hardline floor runs before this step and does not change. Prompts from the parent session do not change. A new test file `tests/tools/test_approval_child_no_owner_prompt.py` has three tests. A child gets a deny with no queued prompt, a child with the setting gets an approval, and the parent still queues the prompt.

## Apply after a Hermes update
```
cd ~/.hermes/hermes-agent
git apply --check <this folder>/hermes-child-no-owner-prompt.patch
git apply <this folder>/hermes-child-no-owner-prompt.patch
hermes gateway restart
```

## Check
<!-- ste:off -->
Checked: `env -u HERMES_HOME -u PYTHONPATH HOME=<empty dir> scripts/run_tests.sh tests/tools/test_approval*.py tests/tools/test_delegate.py` (includes the new test file) gives 1773 passed, 15 failed, 2 skipped on 2026-12-07. The new tests fail without the patch (2 failed, 1 passed). The 15 failures are not from this patch: 13 are scan-time limits that fail under the parallel load and pass in a second run of their files alone; `test_child_dedicated_db_follows_parents_db_path` and `test_reads_and_unprotected_paths_stay_clean[mv {h}2 /tmp/x]` compare `/private/var/...` with `/var/...` on macOS.
<!-- ste:on -->
