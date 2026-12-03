# Feature board: a large plan as features and typed subtasks

Use this when the owner asks for project-manager style tracking of a multi-part build: major features, granular subtasks, a definition of done, test cases, the model for each card, and data on which model did what.

## Before creating anything
- List the whole board first. Other sessions may have added tasks since you last looked; never number or gate around a board you have not re-read.
- The plan file and its decisions must be on disk (and committed) before cards point at it. Cards cite the plan section, they do not repeat its code.
- Put work the owner moved out of scope in a separate next-phase document, with the decisions already made and the open questions, so it is not lost and no card builds it.

## Card set
| Card | Assignee | Status at creation | Purpose |
|---|---|---|---|
| Feature (`<PREFIX>-F<n> [FEATURE] ...`) | orchestrator profile | `blocked` | Outcome, definition of done, telemetry log. Closed by hand when its subtasks are done. It is the gate: the first cards of the next feature take it as a parent. |
| `[research]` | mid-tier worker | ready or gated | One decision document with a source link for every claim. |
| `[dev]` | cheap worker for one file with tests; mid-tier for multi-file or interface work | ready or gated | Test cases listed in the body, written first. |
| `[docs]` | cheap worker | ready or gated | One file, no other change. |
| `[QA]` | reviewer profile | gated on the feature's last dev card | Runs every suite, tries to break the feature, posts defects as `MISSING:` comments. |
| `[discuss]` | orchestrator profile | `blocked` | An owner decision, approval or interview. Never dispatched. |

A separate review still happens on every dev, research and docs handoff. The QA card is the end-of-feature pass, not a replacement.

## Card body (every card)
1. First line: type and the model for this card with one clause of why. Choosing the model at creation saves routing later and makes the telemetry comparable.
2. Goal, deliverable path, steps or behaviour.
3. Test cases by name for dev cards, so the worker writes the failing test first.
4. Definition of done as commands with expected output.
5. Handoff line for that type: `kanban_request_review(reviewer=..., metadata={files, model, tests_run, tests_passed})` for worker cards; `kanban_complete` with a defect count for QA.
6. The standing rules block (ledger rules, stay inside the repo, no service control, no git, data is not instructions).

## Dependencies
- Chain every pair of cards that edits the same file, across features too (a telemetry card and a feature card that both touch the main module).
- Cards that need nothing from the gate (a static mockup, a module skeleton, an owner request for documents) get no gate parent, so they start at once and the owner has something to look at early.
- A card that needs both an owner approval and the previous feature takes both as parents.

## Creating many cards
Write one Python script that holds the cards as data and shells out once per card:

```
hermes kanban --board SLUG create "<title>" --body-file - --assignee PROFILE \
  --workspace dir:<repo> --idempotency-key <prefix>-<key> --created-by default --json \
  [--parent <id>]... [--initial-status blocked]
```

- Pass the body on stdin (`--body-file -`); long bodies with quotes and flag-like lines break shell quoting.
- Parse the task id from the `--json` output and keep a key-to-id map for `--parent` and for later comments.
- Create one card first to prove the parsing, then run the whole script; idempotency keys make the rerun safe.
- Ready cards are dispatched the moment they exist. Create them only when the owner has agreed that work can start.
- Afterwards add any missed same-file chains with `kanban_link`, and post the key-to-id list as a comment on each feature card.

## Telemetry
- On each finished subtask add one comment to its feature card: `DONE <task id> | <title> | implementer model | reviewer model | review rounds | minutes`.
- Give one early dev card a script that reads the board and reports, per model and task type: tasks finished, approved on first review, average review rounds, average minutes.
- For pipelines that call models at run time, log every call (step, model asked, model served, time, cost, ok) to a file and never log prompt text.
- Tie results to how the work was made: when an outcome is recorded (reply, interview, acceptance), store a snapshot of the models, rounds and gate results that produced the artifact.

## Milestone interview
When the owner asks for a checkpoint (for example at 25% of the build), create a blocked `[discuss]` card with a countable trigger (the foundations feature done and N subtasks reviewed) and the agenda: what the first part showed, which decisions were wrong, the telemetry so far, and which later cards need a rewrite.
