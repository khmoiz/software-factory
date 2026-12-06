# Offline stop

When the host has no network, the Hermes agent stops the turn. It does not retry.

## Problem

Before this change, a turn without network did all of these steps, and each step failed:

1. The outer retry loop, with stream retries inside each attempt.
2. Credential pool rotation.
3. Each fallback provider, with its own full retry budget.
4. Five auto-recovery cycles (15 to 60 s each), and each cycle starts the retries again.

In one 15-minute wifi loss, the agent logs showed hundreds of `APIConnectionError` retry lines per minute from workers, subagents and chat turns. No retry can work while the host has no network.

## Change

The change is in `agent/turn_api_error.py` (`handle_api_error`). It runs after the classifier gives its verdict and the error hook fires.

- `host_is_offline(error)` walks the exception chain. It finds `socket.gaierror` (DNS lookup failure) or an `OSError` with `ENETUNREACH`, `ENETDOWN` or `EHOSTUNREACH`. It follows `__cause__`, and `__context__` only when the context is not suppressed.
- On an offline signal, the agent tries the next fallback provider one time. A fallback can work when only the primary route is down (for example a LAN or VPN endpoint, or a bad host name).
- When the chain has no fallback left, the turn stops with `failed=True`, `failure_reason="network_offline"`, `failure_retryable=False`.
- `network_offline` is a site failure code (`agent/turn_failure_copy.py`) on the gateway layer (`agent/error_surface.py`). The chat shows the stop text as written, and the UI does not offer "Switch provider".
- Kanban in-place recovery (`should_recover_turn`) does not re-enter the model, because the result is not retryable.

Provider outages (5xx, timeouts, refused connections, TLS errors) do not match. They keep the normal retry path.

## Files

| File | Content |
|---|---|
| `hermes-offline-stop.patch` | The change and its test, for `hermes-agent` at commit `ae2a81ccc0`. |
| `review-brief-round-1.md`, `review-round-1.md` | First review: REQUEST_CHANGES. |
| `review-brief-round-2.md`, `review-round-2.md` | Second review: APPROVE. |

## Apply

A Hermes update replaces local source edits. After an update, check and apply the patch again:

```sh
cd <hermes-agent checkout>
git apply --check <software-factory>/features/offline-stop/hermes-offline-stop.patch
git apply <software-factory>/features/offline-stop/hermes-offline-stop.patch
```

If the check fails, the upstream code changed. Port the change by hand and run the tests again.

## Tests

New file: `tests/agent/test_offline_turn_exit.py`.

- An offline error stops the turn after 1 API call. The agent tries the fallback 1 time. Kanban recovery refuses the result, and accepts the same result with `failure_retryable=True` (this proves the gate).
- Offline signals: `EAI_AGAIN`, `ENETUNREACH`, `ENETDOWN`, `EHOSTUNREACH`.
- Not offline: connection refused, timeout, 503, each inside a wrapped chain.
- A suppressed stale DNS error does not match. A cyclic chain stops.

Run (the test guard refuses the real Hermes home, so give the run a separate `HOME`):

```sh
env -u HERMES_HOME -u PYTHONPATH HOME=<empty dir> scripts/run_tests.sh \
  tests/agent/test_offline_turn_exit.py tests/agent/test_*retry*.py tests/agent/test_*error*.py \
  tests/agent/test_*recover*.py tests/agent/test_*fallback*.py tests/agent/test_*failed_turn*.py \
  tests/agent/test_kanban_turn_recovery.py -q
```

Result on 2026-12-06: 113 files, 1288 passed, 0 failed, 1 skipped.

## Review

Reviewer: `reviewer-sonnet`, one-shot, diff in the brief.

- Round 1: REQUEST_CHANGES. The check skipped the fallback provider, the chain walk could match a stale error, and the tests had gaps. We fixed all of them.
- Round 2: APPROVE. One nit was not done: flush the buffered retry status before the return. On the first attempt, the buffer is empty at this point.
- After round 2: we added `network_offline` to the site codes and the gateway layer, because the reviewer asked about callers that read `failure_reason`. Tests ran again (result above).

## Known limits

- The UI fallback line can say "unavailable (request timeout)" for these errors. The log chain under it is still `APIConnectionError <- ConnectError <- gaierror ([Errno 8] nodename nor servname provided)`, so the check matches it.
- A short DNS blip (`EAI_AGAIN`) ends the turn. This is the owner's intent: no network, no work.
- The Kanban dispatcher can still start a new worker for the card later. That worker stops after 1 API call if the network is still down.
- The agent does not start again by itself when the network comes back. Run the work again.
