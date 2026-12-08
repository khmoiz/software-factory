# Performance work (perf releases, perf PRs, latency budgets)

## Plan from a measured baseline
- Post the baseline on the perf ticket before planning: release build, each command 3 runs on a warm file cache (discard a first cold run, which can be 2x slower), `/usr/bin/time -l` for wall time and peak memory, the data size (file count and MB, never content), binary size, and the cost of the agent paths (one MCP call, one `--watch` change). Name the top cost from the numbers (re-reading all input per call) and list what is still unmeasured.
- Then one measuring worker (no code changes): profile a release build with debug symbols in a separate target dir (`CARGO_PROFILE_RELEASE_DEBUG=true CARGO_TARGET_DIR=<scratch>`) under macOS `sample`, name the top 5 functions with their share, time the external commands alone (`ps`, `lsof`), measure agent-path latency, and run a synthetic tree at 10x the file count (invented data, trashed after) to expose O(n^2) paths.
- Each perf ticket carries a numeric budget against the measured value. A speculative item is filed as conditional on the other budgets not being met. Land the bench/budget-test ticket first so later perf PRs prove their gain with it. Skip work the profile shows is cheap (a 25 ms process scan is not worth a cache).

## Every perf PR
- Proof of unchanged output: BEFORE editing, save the old release binary, then run old and new on the fixtures AND on the owner's real data, mask the run-time field (`generated`), compare with `cmp` only and report "identical" or a count (never print content). The orchestrator reruns that `cmp` and the budget timings itself before review and puts the numbers in the round line, so reviewers check logic, not claims.
- A PR that meets part of its budget and shows the rest of the cost lies outside its scope: merge it with the measured numbers and `Refs #N`, so the budget ticket stays open. Never close a budget ticket on a number that missed it.

## Latency budgets
- Measure with no worker running (hold dispatches, tell reviewers not to bench), 7-15 runs per build, main and head back to back, `uptime` before and after.
- When a latency budget misses, do not re-run hoping for an idle host. Run a no-code spike: (a) time the OS event delivery alone with a tiny standalone probe on the same crate and features; (b) timestamp each step inside the tool (callback, wait done, read done, printed) in ONE long-running process. The step where the time jumps is the cause.
- macOS stretches short timed waits (`sleep`, `recv_timeout`, `Condvar`: a 20 ms wait took about 150 ms), so an event loop that debounces with a timer is slow there. Drain the queue with `try_recv` until empty and read at once (event-driven, no timer). The owner rejects polling and asks "why not events" when a number looks slow: answer with where the time goes, step by step.
- A bench that starts a new watcher per sample measures OS stream start-up (FSEvents can deliver late right after a stream starts). Time many appends in ONE long-running watcher.
- Run a changed bench script against `main` from a throwaway worktree of `main` with the new script copied in: the script finds the repo from its own path, so a scratch copy fails silently. Hide no stderr on a bench run you depend on.

## Tests for event-driven code
- Assert properties, not counts that depend on the OS notifier: at least one read, the final state seen, and no reads after the writes stop (count stable over a second quiet window). Windows reports more than one notice per write, so "two writes give 1 or 2 reads" failed there with 4 while macOS and Linux passed. PR CI on Linux does not show this; the release PR's all-OS run did.

## Optional perf work
- Work the owner leaves to judgment (parallel read, a cache): spike it first with numbers on the owner's data and a 10x invented tree, byte-identical output, lines added, and how it fits the current reader shape (future sources must stay easy to add). File it only when the gain is clear and it does not make other features fragile. Put it in a PATCH version when the owner says so.

## Release notes for a perf release
- Every number names the build it was measured on. The old-version column comes from the old version's own baseline (or its tag), never from a later `main` that already had part of the work; say so when the baseline commit is not the tag. Explain a large jump in one line ("each call read every file again"). Alignment checks each number against the PR that measured it.
