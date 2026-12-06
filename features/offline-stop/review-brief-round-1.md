# Review brief: offline stop (Hermes agent retry loop)

Ponytail level full applies.

## Problem
When the host loses wifi, every agent turn retries the API call. Each turn does: outer retries x inner stream retries, then a fallback provider, then 5 auto-recovery cycles. Logs on 2026-12-06 09:20-09:34 show hundreds of APIConnectionError retry lines per minute. No retry can work while the host has no network.

## Change
In `agent/turn_api_error.py`, `handle_api_error` now checks `host_is_offline(api_error)` before classification. If the error chain has `socket.gaierror` (DNS lookup failure) or an OSError with ENETUNREACH, ENETDOWN or EHOSTUNREACH, the turn stops at once. The result is failed, `failure_reason="network_offline"`, `failure_retryable=False`. The pattern copies the interpreter-shutdown exit just above it. Kanban in-place recovery (`should_recover_turn`) does not retry a result with `failure_retryable` not True.

## Tests run
`scripts/run_tests.sh` on 105 test files (retry, error, recover, fallback, api_error, connection, autorecover, kanban_turn_recovery, interpreter_shutdown, the new test file): 1193 passed, 0 failed, 1 skipped.

## What to review
1. Is the logic correct? Can a normal provider outage (5xx, timeout, connection refused, TLS error) match `host_is_offline` by mistake?
2. Is a DNS failure a safe signal for "host offline"? Name the false positives (for example a wrong base_url host name, a short DNS blip) and say if they are acceptable.
3. Is the check at the correct place in the handler? Does it skip something that must run first?
4. Is the new test sufficient?

Give a verdict: APPROVE or REQUEST_CHANGES, then a numbered list of findings with severity. Keep it short.

## Diff
```diff
diff --git a/agent/turn_api_error.py b/agent/turn_api_error.py
index 6c235d2b5f..0ee31faecd 100644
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
@@ -120,6 +122,18 @@ def handle_api_error(
             "failure_reason": "interpreter_shutdown", "failure_retryable": False,
         })
 
+    # No network on this host (DNS or route gone): every retry, fallback and recovery cycle
+    # would fail the same way, so stop the turn now instead of burning attempts.
+    if host_is_offline(api_error):
+        logger.warning("%sNetwork unavailable — stopping turn at API call #%d (%s)",
+                       agent.log_prefix, api_call_count, api_error)
+        _offline_summary = "Stopped: no network connection. Run it again when the network is back."
+        return _verdict("return", {
+            "final_response": _offline_summary, "messages": messages, "api_calls": api_call_count,
+            "completed": False, "failed": True, "error": _offline_summary,
+            "failure_reason": "network_offline", "failure_retryable": False,
+        })
+
     _compressor = getattr(agent, "context_compressor", None)
     _ctx_len = getattr(_compressor, "context_length", 200000) if _compressor else 200000
     classified = classify_api_error(
@@ -235,6 +249,25 @@ def handle_api_error(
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
+        exc = exc.__cause__ or exc.__context__
+    return False
+
+
 def _is_local_validation_error(api_error: Any) -> bool:
     """ValueError/TypeError are local bugs, except: UnicodeEncodeError (surrogate recovery
     path), json.JSONDecodeError / provider stream-parse ValueErrors (transient provider/network failure, must retry),
diff --git a/tests/agent/test_offline_turn_exit.py b/tests/agent/test_offline_turn_exit.py
new file mode 100644
index 0000000000..b309d763d1
--- /dev/null
+++ b/tests/agent/test_offline_turn_exit.py
@@ -0,0 +1,48 @@
+"""No network on the host (DNS or route gone): the turn stops after one API call,
+with no retries, no fallback and no auto-recovery cycles."""
+
+import socket
+
+import httpx
+
+from agent.turn_api_error import host_is_offline
+from tests.agent.test_interpreter_shutdown_turn_exit import _make_agent
+
+
+class _OfflineCompletions:
+    def __init__(self):
+        self.calls = 0
+
+    def create(self, **kwargs):
+        self.calls += 1
+        try:
+            raise socket.gaierror(8, "nodename nor servname provided, or not known")
+        except socket.gaierror as dns:
+            raise ConnectionError("Connection error.") from dns
+
+
+def test_offline_error_stops_turn_without_retry(monkeypatch):
+    completions = _OfflineCompletions()
+    agent = _make_agent(monkeypatch, completions)
+
+    result = agent.run_conversation("hello")
+
+    assert completions.calls == 1
+    assert result["failed"] is True
+    assert result["failure_reason"] == "network_offline"
+    assert result["failure_retryable"] is False
+
+
+def test_real_httpx_dns_failure_is_offline():
+    try:
+        httpx.get("https://no-such-host.invalid/", timeout=5)
+    except httpx.ConnectError as exc:
+        assert host_is_offline(exc)
+    else:
+        raise AssertionError("expected a DNS failure")
+
+
+def test_provider_errors_are_not_offline():
+    assert not host_is_offline(ConnectionRefusedError(61, "Connection refused"))
+    assert not host_is_offline(TimeoutError("timed out"))
+    assert not host_is_offline(Exception("API down"))
```
