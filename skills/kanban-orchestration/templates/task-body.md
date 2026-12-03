## Inputs
<parent task ids and the files they produce; omit for root tasks>

## Deliverable
`<exact path>`.
- Your files only: `<path>`, `<test path>`, `<own folder>/`  (the file-lock hook reads this exact line; scope additions go in a comment line starting `Files add:`)

## Scope
- <what to compare or build, as concrete checklist items>
- <required evidence per item: official URL, LICENSE file link, release + date, advisory links>

## Acceptance
- <checkable criteria the reviewer maps evidence to>

## Ledger rules (binding)
- The Kanban board `<slug>` is the source of truth. Only the orchestrator creates tasks. Do NOT call kanban_create. Missing work → kanban_comment starting with `MISSING:`.
- Record intents, findings and blockers on this task (kanban_comment / kanban_block with the correct kind). Never fabricate to get unstuck; unverifiable → [unverified].
- When finished: kanban_request_review(reviewer="reviewer-sonnet", summary=..., metadata={"files": [<every file you created or changed>], "sources": [...], "model": "<your model id>", "local_tools": [...]}). Do not self-complete.
- Local tools first: <the project's code index and decision recall commands>. Read only the lines and sections they name.
- <development cards> The handoff contains the command and exit code of one scripted check that exercises this feature.
- Brief: <repo>/docs/BRIEF.md. Read it first; it is binding.

## Hard rules
- <phase limits: e.g. documents only, no code, no cloud resources, no accounts, no git, no deletes>
- No secrets, keys or real customer data anywhere.
- Never read, list or search outside `<repo>` (no find/grep/ls/rg/mdfind on ~, /Users, /, ~/Library, ~/Documents, ~/Downloads, ~/Music, ~/Pictures or iCloud). A path outside the repo is given in this body; otherwise kanban_block.
- Do not start, stop or restart any live service or scheduled job; the orchestrator does that after review.
- Use <date> as the "verified on" date.
