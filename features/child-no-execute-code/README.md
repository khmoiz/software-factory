# Child agents get no execute_code

## Problem
A subagent (delegate_task child) used `execute_code`. In a gateway session, `execute_code` asks the owner to approve the whole script. So a child sent an approval prompt to the owner. The owner was away, the request lapsed, and the review stopped with no verdict (software-factory PR #125, round 2). Children already lose `clarify` because they must not ask the owner. `execute_code` did the same thing by a side route.

## Change
`tools/delegate_tool_toolsets.py`: add `execute_code` to `DELEGATE_BLOCKED_TOOLS`. Children keep the terminal and file tools. Two tests in `tests/tools/test_delegate.py` change to match. Upstream keeps `execute_code` for children on purpose. This is a local patch.

## Apply after a Hermes update
```
cd ~/.hermes/hermes-agent
git apply --check <this folder>/hermes-child-no-execute-code.patch
git apply <this folder>/hermes-child-no-execute-code.patch
hermes gateway restart
```

## Check
<!-- ste:off -->
Checked: `env -u HERMES_HOME -u PYTHONPATH HOME=<empty dir> scripts/run_tests.sh tests/tools/test_delegate.py tests/tools/test_delegate_toolset_scope.py tests/tools/test_delegate_composite_toolsets.py` gives 70 passed, 1 failed on 2026-12-07. The failure is not from this patch: `test_child_dedicated_db_follows_parents_db_path` compares `/private/var/tmp/...` with `/var/tmp/...` on macOS.
<!-- ste:on -->
