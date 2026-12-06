Verdict: REQUEST_CHANGES

I reviewed from the diff only. The repo read was blocked for my profile, so I did not open the rest of `handle_api_error` or the fallback and credential-pool code. Findings 1, 2 and 4 hold from the diff alone. Finding 3 depends on code I did not read.

1. **Must fix: it skips the fallback provider.**
   - `EHOSTUNREACH` and `ENETUNREACH` describe one route, not the whole host. A LAN provider that is off, or a VPN-only provider with the VPN down, returns "No route to host". Your primary is a LAN gateway, so this case is realistic.
   - A DNS failure on a wrong or dead `base_url` also matches. In both cases a cloud fallback would have worked.
   - The check runs before classification and fallback, so the turn dies with a "no network" message that is wrong.
   - Fix: stop only after the fallback options are used up. Alternatively, if a fallback is configured, let the check fall through to the normal path.

2. **Must fix: the `__cause__ or __context__` walk can match the wrong error.** `__context__` is set implicitly. Suppose a stale `gaierror` from an earlier attempt is being handled when a real 5xx or timeout is raised. The 5xx then looks "offline". Follow `__cause__` only, plus `__context__` when `__suppress_context__` is false. A 5xx (an `HTTPStatusError`) has no socket errno in its chain, so plain provider outages are otherwise not matched.

3. **Should fix: what the early return skips.** I could not check this. Confirm that the interpreter-shutdown exit this copies also skips the same things. These are credential-pool marking, usage and trace accounting, and any partial streamed text. Then confirm none of them is needed on the offline path.

4. **Should fix: the tests.**
   - `test_real_httpx_dns_failure_is_offline` makes a real DNS lookup. ISPs and captive DNS that hijack NXDOMAIN make it fail, and a slow resolver makes it flaky. Raise a fake `gaierror` instead. The first test already covers the chain.
   - There is no positive case for `ENETUNREACH`, `ENETDOWN` or `EHOSTUNREACH`. There is no test for a cyclic chain, which the `seen` set exists to handle.
   - There is no test that a configured fallback is still tried. That is finding 1, and it would fail today.
   - There is no test that Kanban `should_recover_turn` refuses this result.
   - `ConnectionRefusedError(61, ...)` is a macOS-only number. Use `errno.ECONNREFUSED`.
   - The negative tests should include a refused or timed-out connection wrapped in an `APIConnectionError`-style chain.

5. **Acceptable: false positives on DNS.**
   - A short DNS blip (`EAI_AGAIN`) now ends the turn as non-retryable. Before, the auto-recovery ladder might have survived it. Accept this if you want that trade, but it contradicts the "no retry can work" claim. A one-retry grace for `EAI_AGAIN` is cheap if you want it.
   - A wrong `base_url` host name is fine to fail fast. It never worked, and the new message is clearer than the old retries.

Verdict: fix 1 and 2 first, then 4.

Not checked: the rest of `handle_api_error`, `turn_recovery_autorecover`, and the `should_recover_turn` claim.

