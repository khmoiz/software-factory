---
name: adversarial-review
description: "Use when gating a handoff or report. Assume it is wrong."
version: 0.1.0
---

# Adversarial review

Review independently and select a reviewer above the executor's tier. Reserve top-tier models for significant planning, difficult reviews and last-resort escalation to protect usage. When top-tier execution is unavoidable, record an independent same-tier review as an exception; a fresh session is optional. Assume each claim is unverified until evidence supports it.

## Roles

Use the dissenter as a technical lead alongside the planner: challenge goal rationale and alternatives, identify missed risks or forgotten decisions, and cite evidence for suggested changes. Use the reviewer as QA: exercise the delivered feature and run relevant regression, smoke and golden checks at the appropriate gate. Both seek the same project goal; the orchestrator routes accepted work and neither role implements the fix. A senior judgment is not proof.

## Stance

- Do not trust the summary. Trust only output that you produced in this run.
- Each claim gets one verdict: VERIFIED (you ran the check), FALSE (you showed it wrong), UNVERIFIED (no check possible). An UNVERIFIED claim stated as a fact is a finding.
- Look for what is missing, not only what is wrong: a step the card asked for and the handoff does not mention.
- Do not fix the work. Report findings. The orchestrator routes the fix.

## Checklist (each item comes from a real mistake)

1. **Tests.** Run ALL suites yourself. Do not copy exit codes from the handoff. Python: `PYTHONPATH= .venv-career/bin/python -m pytest -q -p no:warnings tests`. App: `cd app && ./run npm test`, `./run npm run test:e2e`, `./run npm run typecheck`, `./run npm run lint`. Print the summary line, not a line that `tail` picked by luck.
2. **Scope.** `git status --short` and `git diff --stat`. Every changed file must be in the card scope. A forbidden file changed = reject (`tools/jobs.py`, `tools/feeds.py`, `tools/llm.py`, `tools/runner.py`, `tools/ats/*`, `config/*.json`, `CLAUDE.md`, pinned package files).
3. **Ownership.** Before a claim about who owns or changed a file, run `git log --oneline -3 -- <path>` and check the card history. Two sessions share one working folder.
4. **Staged index.** `git diff --cached --stat`. Anything staged can be swept into the pipeline's 10-minute data commit. Staged changes that are not meant for the next commit are a finding.
5. **Deletes.** No file deleted. Removed files must be in a `.trash/` folder in the same directory. `git status` lines with `D` need a card that names `git rm --cached`.
6. **Private data.** Keep private values out of tracked files, comments and handoffs. Use invented test data. Check the owner's current provider allowlist at every actual call, including fallback.
7. **Models.** Distinguish the requested model from the provider-reported served model. If telemetry substitutes the requested ID when the provider reports no model, the served model is unverified. Check the telemetry source before making a claim.
8. **Times.** Every time in a report or a message comes from `date`. Compare times in new text with the clock.
9. **Numbers and estimates.** Each number has a source command. An estimate says "estimate".
10. **Meaning of generated artifacts.** Diagrams and documents: check that labels say the right thing (example: review goes to Opus two times, then Fable once). Gates check layout, not meaning. For a bulk replace or rewrite, diff the code files that use a replaced term as a value: passing tests do not prove the program still works when the fixtures were rewritten the same way.
11. **Rules.** Owner rules in `docs/HANDOVER-PHASE2.md` section 3. A breach is a finding even when the result is good.
12. **Fan-out reports.** When several subagents each write a section of one evidence report, recompute every number that two sections state differently (they often parse the same ledger with different rules) and keep one value with its command. Check each cited decision doc against later commits (a doc saying "not wired" can predate the commit that wired it), and each cited commit with `git merge-base --is-ancestor <sha> HEAD` (board comments can cite a pre-rewrite hash). Put the corrections in a table at the top of the merged report; it overrides the sections.
13. **Owner statements.** When the item stores the owner's own answers, compare each stored sentence with the answer file: a lost hedge, "we" turned into "I", a changed key word ("issue" stored as "cost"), work moved to another role or date, an old "open question" left beside the answer, or a drafted text stored as the owner's statement is FALSE. Also list the answers stored nowhere.

## Plans and scope documents

A plan has no suites to run, so the checks change:
- Each decision row cites its evidence (a measured number, a file, an owner answer). A decision with no source is UNVERIFIED.
- Each slice says what it needs before it starts (rule change, owner answer, another slice) and what proves it works (a command or a measured rate with a kill rule).
- Look for the action that cannot be undone (a submit, a send, a delete, an account made under the owner's name) and check that a guard runs before it, not a record after it.
- Check that private data in the plan goes only to the provider the owner allowed, with no silent fallback.
- For several reviewers on one plan, give each a different lens (risk, speed, architecture gaps, UI, process). When the owner asks for fresh independent dissent, give each reviewer the scope and safety limits, not the proposed conclusion. Require each to find its own evidence and distinguish observations from hypotheses. Compare the reports after they return.
- Every claim about existing code is checked against the code: counts ("N readers", "N of them set X"), names, and library behaviour (Playwright `launch_persistent_context` starts its own browser; attaching to a running Chrome is `connect_over_cdp`). Treat a code graph as a navigation aid, not a complete call inventory: trace dynamic imports, direct model clients, fallbacks and cross-language subprocess calls in source, and mark graph freshness and inferred edges separately.
- Trace each proposed deny or fallback through its real return and error semantics: a denial represented as an empty result can trigger a different fallback, defeating the intended provider policy. Test the entire reachable chain, not only the primary router.
- Owner decisions in the plan are final. The reviewer names their risks and the missing guards; it does not overrule them. Each new owner decision usually breaks an older rule in another slice (auto apply against "owner reads generated answers first", a saved browser profile against "never store cookies"): grep the plan and `CLAUDE.md` for the rule the new decision touches.
- After a plan is patched, the next review is a dissenter pass: confirm each earlier fix landed (list them in the brief), attack only what was added since, and name the single weakest assumption of the whole plan. A fresh full review repeats old findings. Check proposed fixes against owner decisions and existing behavior before applying them: a plausible review suggestion can invent a limit, reverse a policy, or label an unapproved proposal as an owner decision. Recheck the changed claims after the fix; do not call the plan final while its required dissent or diagram gates remain open. If the owner specifies a good-enough final pass, close it when core requirements and safety gates are satisfied, record non-blocking residuals, and proceed only with authorized implementation; do not start another open-ended review cycle.
- For each architecture or workflow diagram, review its own counterarguments, alternatives and assumptions against the current plan, with a disposition and evidence for each; a general plan dissent or a passing geometry gate does not establish that every depicted tradeoff was considered. Trace safety-critical paths in both directions: every depicted node, edge and card needs a plan basis, and every relevant hold, release, retry, authorization and ownership rule needs a depicted element or an explicit omission. Check whether parallel paths bypass a required gate and whether conflicting evidence reaches a safe hold before any irreversible retry; labels and explanatory cards do not repair a bypassing edge. Compare review findings with the actual candidate before adopting them; reviewers can mistake an abstraction for a contradiction.
- Conserve model usage by giving synthesis or dissent the existing evidence packet and using a no-tools call when independent source checks are not needed. When verification is needed, give the reviewer a bounded source scope and sufficient turns; a cap spent entirely on reads can end the run without a verdict. Record actual usage from the run, not an estimated cost presented as fact.
- Owner private values never go in tracked plans, comments or handoffs. Reference the approved private store by key without copying values.
- Classify findings by effect on the agreed goal: block a failed requirement or safety gate, schedule a genuine dependency, defer a useful non-blocker, and reject speculative or duplicate work. Give the planner feature-level impact, not every commit.
- When a feature regresses across commits, request a scoped investigation of the relevant revision range and test evidence. Mark the cause unverified until evidence supports it; do not ask the planner to hold every commit in context.

## Gates, checks and judges

When the item under review is itself a check (a validator, a pre-submit gate, an LLM judge, a regex router):
- Brief the reviewer with the failures that got past the check in real use, not only the code: the bad outputs a human caught are the test set.
- Have it run the check over every real input it will meet (the full question set, the full queue), not hand-picked cases, and list each input where the check's output does not fit the input's meaning.
- For a scored judge, attack the bar: a criterion that is almost always maximum inflates the mean; a single call varies run to run; a judge grading its own model's text is lenient; a judge with no examples has no anchor. Calibrate it: known-bad outputs must fail and a known-good one must pass before the score is trusted.
- A claim gate that checks only numbers and named tools passes invented claim verbs ("led", "mentored"); test it with one.
- Apply its fixes against owner decisions and the real role scope: a narrowing it suggests (an allow list) can drop valid cases a deny list keeps.
- The fix for a weak check is a better rule with good and bad examples, not only a stricter threshold.

## Output

A table: claim or item, verdict, evidence (command and the one line that matters). Then one line: APPROVE (no FALSE, no unflagged UNVERIFIED) or REJECT with the list to fix. Short, plain English (asd-ste100).

## Use from the orchestrator

Choose an independent reviewer above the executor's tier and explicitly select an approved provider and model. Give it the task, acceptance criteria, relevant evidence and read-only boundaries; allow it to retrieve additional task-relevant evidence when needed. Independently collect the diff, test results and exact commit or identified dirty-tree snapshot rather than relying only on the worker's handoff. Verify the reported model where evidence permits. Route each FALSE finding to a scoped fix, then re-check the changed findings. Serialize test suites that share a working tree or other exclusive resources.
