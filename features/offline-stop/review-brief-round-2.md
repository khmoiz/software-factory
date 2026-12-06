# Review brief, round 2: offline stop (Hermes agent retry loop)

Ponytail level full applies. You reviewed round 1 and gave REQUEST_CHANGES. Check that each finding is fixed. Give a verdict: APPROVE or REQUEST_CHANGES, then a short numbered list.

## Owner intent
When the host has no network, the agent must stop work. It must not keep retrying.

## Round 1 findings and responses
1. Fallback skipped. FIXED: the check now runs after classification and the error hook. On an offline signal it calls `agent._try_activate_fallback(...)` once. If a fallback activates, the turn restarts on it (same `_arm_fallback_restart` path as `settle_unrecovered_error`). Each fallback in the chain gets one try. When none is left, the turn stops.
2. Stale `__context__` match. FIXED: the walk follows `__cause__`, else `__context__` only when `__suppress_context__` is false. Test added.
3. What the early return skips. RESPONSE: the check now runs after `_invoke_api_request_error_hook`, so the error hook still fires. It skips credential-pool rotation (no use offline), the retry backoff and the auto-recovery ladder (intended). Partial streamed text: a DNS or route error fails at connect time, before any text streams. The interpreter-shutdown exit uses the same result shape.
4. Tests. FIXED: the real DNS test is removed. Parametrized positives for EAI_AGAIN, ENETUNREACH, ENETDOWN, EHOSTUNREACH. Negatives use errno.ECONNREFUSED, timeout and a 503, each inside a wrapped chain. Cyclic chain test. Fallback-tried-once test. Kanban `should_recover_turn` refuses the result (and accepts the same result marked retryable, which proves the gate).
5. EAI_AGAIN blip ends the turn. ACCEPTED: this is the owner's intent.

## Tests run
`scripts/run_tests.sh` on 105 files (retry, error, recover, fallback, api_error, connection, autorecover, kanban_turn_recovery, interpreter_shutdown, new file): 1200 passed, 0 failed, 1 skipped.

## Diff
```diff
diff --git a/agent/turn_api_error.py b/agent/turn_api_error.py
index 6c235d2b5f..cff00f6139 100644
--- a/agent/turn_api_error.py
+++ b/agent/turn_api_error.py
@@ -9,8 +9,10 @@ fallback → terminal result) and the interruptible backoff. Nothing here import
 from __future__ import annotations
 
 from dataclasses import dataclass
+import errno
 import json
 import logging
+import socket
 import ssl
 import time
 from typing import Any, Dict, Optional
@@ -143,6 +145,24 @@ def handle_api_error(
         reason=classified.reason.value,
     )
 
+    # No network on this host: retries, credential rotation and recovery cycles all fail the same
+    # way. Try the next fallback once (a down LAN/VPN route or a bad host name may be primary-only),
+    # then stop the turn instead of burning attempts.
+    if host_is_offline(api_error):
+        if agent._try_activate_fallback(reason=classified.reason, reset_at=None):
+            from agent.conversation_loop import _arm_fallback_restart
+            active_system_prompt = _arm_fallback_restart(agent, api_messages, active_system_prompt, _retry)
+            retry_count = compression_attempts = 0
+            return _verdict("break")
+        logger.warning("%sNetwork unavailable — stopping turn at API call #%d (%s)",
+                       agent.log_prefix, api_call_count, api_error)
+        _offline_summary = "Stopped: no network connection. Run it again when the network is back."
+        return _verdict("return", {
+            "final_response": _offline_summary, "messages": messages, "api_calls": api_call_count,
+            "completed": False, "failed": True, "error": _offline_summary,
+            "failure_reason": "network_offline", "failure_retryable": False,
+        })
+
     _recovered, recovered_with_pool = recover_after_classification(
         agent, api_error, classified, _retry, status_code=status_code, error_context=error_context,
         messages=messages, api_messages=api_messages,
@@ -235,6 +255,26 @@ def handle_api_error(
     return _verdict(_ue.action, _ue.result)
 
 
+_OFFLINE_ERRNOS = {errno.ENETUNREACH, errno.ENETDOWN, errno.EHOSTUNREACH}
+
+
+def host_is_offline(api_error: Any) -> bool:
+    """True when the error chain shows this host has no network: a DNS lookup failure
+    (``socket.gaierror``) or an unreachable network/host errno. Provider outages (5xx,
+    timeouts, refused connections) are not offline and keep the normal retry path."""
+    seen: set[int] = set()
+    exc = api_error
+    while exc is not None and id(exc) not in seen:
+        seen.add(id(exc))
+        if isinstance(exc, socket.gaierror):
+            return True
+        if isinstance(exc, OSError) and exc.errno in _OFFLINE_ERRNOS:
+            return True
+        # Implicit __context__ only when not suppressed: a stale handled error must not match.
+        exc = exc.__cause__ or (None if exc.__suppress_context__ else exc.__context__)
+    return False
+
+
 def _is_local_validation_error(api_error: Any) -> bool:
     """ValueError/TypeError are local bugs, except: UnicodeEncodeError (surrogate recovery
     path), json.JSONDecodeError / provider stream-parse ValueErrors (transient provider/network failure, must retry),
diff --git a/tests/agent/test_offline_turn_exit.py b/tests/agent/test_offline_turn_exit.py
new file mode 100644
index 0000000000..589b30af7f
--- /dev/null
+++ b/tests/agent/test_offline_turn_exit.py
@@ -0,0 +1,85 @@
+"""No network on the host (DNS or route gone): the turn tries the next fallback once, then
+stops, with no retries and no auto-recovery cycles. Provider outages keep the retry path."""
+
+import errno
+import socket
+
+import pytest
+
+from agent.kanban_turn_recovery import should_recover_turn
+from agent.turn_api_error import host_is_offline
+from tests.agent.test_interpreter_shutdown_turn_exit import _make_agent
+
+
+def _wrapped(inner: BaseException) -> Exception:
+    """An APIConnectionError-style chain: the client error raised ``from`` the socket error."""
+    try:
+        raise inner
+    except BaseException as low:
+        try:
+            raise ConnectionError("Connection error.") from low
+        except ConnectionError as top:
+            return top
+
+
+class _OfflineCompletions:
+    def __init__(self):
+        self.calls = 0
+
+    def create(self, **kwargs):
+        self.calls += 1
+        raise _wrapped(socket.gaierror(socket.EAI_NONAME, "nodename nor servname provided, or not known"))
+
+
+def test_offline_error_stops_turn_without_retry(monkeypatch):
+    completions = _OfflineCompletions()
+    agent = _make_agent(monkeypatch, completions)
+    fallback_tries = []
+    monkeypatch.setattr(agent, "_try_activate_fallback", lambda **kw: fallback_tries.append(kw) or False)
+
+    result = agent.run_conversation("hello")
+
+    assert completions.calls == 1
+    assert len(fallback_tries) == 1  # the fallback chain still gets its chance first
+    assert result["failed"] is True
+    assert result["failure_reason"] == "network_offline"
+    assert result["failure_retryable"] is False
+    # kanban does not re-enter the model; the same result marked retryable would
+    assert should_recover_turn(result, attempt=0, task_id="t_offline") is False
+    assert should_recover_turn({**result, "failure_retryable": True}, attempt=0, task_id="t_offline") is True
+
+
+@pytest.mark.parametrize("inner", [
+    socket.gaierror(socket.EAI_AGAIN, "Temporary failure in name resolution"),
+    OSError(errno.ENETUNREACH, "Network is unreachable"),
+    OSError(errno.ENETDOWN, "Network is down"),
+    OSError(errno.EHOSTUNREACH, "No route to host"),
+])
+def test_offline_signals(inner):
+    assert host_is_offline(_wrapped(inner))
+
+
+@pytest.mark.parametrize("inner", [
+    ConnectionRefusedError(errno.ECONNREFUSED, "Connection refused"),
+    TimeoutError("timed out"),
+    Exception("Error code: 503 - overloaded"),
+])
+def test_provider_errors_are_not_offline(inner):
+    assert not host_is_offline(_wrapped(inner))
+    assert not host_is_offline(inner)
+
+
+def test_suppressed_stale_dns_error_is_not_offline():
+    try:
+        try:
+            raise socket.gaierror(socket.EAI_NONAME, "stale")
+        except socket.gaierror:
+            raise Exception("Error code: 503") from None
+    except Exception as exc:
+        assert not host_is_offline(exc)
+
+
+def test_cyclic_chain_terminates():
+    a, b = Exception("a"), Exception("b")
+    a.__cause__, b.__cause__ = b, a
+    assert not host_is_offline(a)
```
