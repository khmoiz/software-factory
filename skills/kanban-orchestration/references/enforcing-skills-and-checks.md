# Enforcing skills and checks on cards

Use this when the owner asks whether agents really use a skill or a local tool, or asks for lower token use across workers.

## 1. Find out what is true

Three different facts. Report each one separately.

| Fact | How to check |
|---|---|
| Installed | `find ~/.hermes/profiles/<profile>/skills -maxdepth 3 -iname "<skill>*"` for each worker and reviewer profile |
| Named on cards | `hermes kanban --board SLUG show <id>` and look for the `skills:` line and the body text |
| Used | The handoff metadata of finished runs |

A text search of session logs does not prove use. The skill index and the repo's instruction file are loaded into every session, so every session matches the tool names.

## 2. Force-load skills

- New card, CLI: `hermes kanban --board SLUG create "<title>" ... --skill ponytail --skill asd-ste100`.
- New card, tool: the `skills` field of `kanban_create`.
- The skill must be installed in the assignee's profile.
- The worker still decides whether to obey a loaded skill. The handoff is where you see it.

### Cards that already exist

No CLI command edits the skills of an existing card (`edit`, `assign`, `reassign` and `set-model` do not). The field is the `skills` column of `tasks` in `~/.hermes/kanban/boards/<slug>/kanban.db`, stored as a JSON list.

1. Copy the database file to scratch first.
2. Update only cards that are not running and that belong to worker or reviewer profiles:
   ```
   sqlite3 "$db" "update tasks set skills='[\"ponytail\", \"asd-ste100\"]' where title like '<prefix>%' and status in ('todo','ready','blocked','triage') and assignee in ('worker-haiku','reviewer-sonnet') and skills is null; select changes();"
   ```
3. Confirm with `hermes kanban --board SLUG show <id>`: the `skills:` line must list them.
4. Tell the owner the count, that running cards were not changed, and where the copy is.
5. Leave another session's cards alone. Send that session the text instead.

## 3. Local tools first

Put one short block on every open card (a comment for existing cards, the body for new ones):

1. Query the code index before reading a code file, and read only the lines it names.
2. Use the code graph to see how functions connect.
3. Read only the named sections of the specification and the plan.
4. Recall logged decisions once at the start.
5. Follow the project's research order.
6. Keep long tool output out of comments and handoffs.
7. List the local tools used in the handoff metadata (`"local_tools": [...]`).

Check what each index covers before you promise a saving. A graph built for one folder does not cover a new folder.

A comment loop that selects cards by a title pattern can hit the wrong cards. Print the matched titles, and post a `correction:` comment on any card that got the text in error.

## 3a. Usage audit with percentages

When the owner asks "are you using all the tools and skills I gave you" with a share per tool:

1. Count from the board database with one script (`~/.hermes/kanban/boards/<slug>/kanban.db`): forced skills per card from `tasks.skills` (JSON list), and tool or skill mentions per card in `tasks.body`, `task_comments.body` and the run summaries in `task_runs`. Divide by the phase cards (title prefix), not the whole board.
2. Say that a mention is an upper bound, not proof of use, and mark the rows that standard card text inflates (a rule that says "no password in a screenshot" counts as a vision mention). Next to each number, say how the tool is really used, from what you know of the code (for example, Playwright renders every PDF and runs the e2e suite, but is not used for form filling yet).
3. List every installed skill, the profile `skills.auto_load` lists (`hermes -p <p> config get skills.auto_load`), the MCP servers (`hermes mcp list`), and the 0% rows that matter to the project, each with one proposed card or force-load.
4. Code coverage needs a coverage plugin (`pytest-cov`, the vitest coverage package). If it is not installed, say "not measured" and ask before installing; never estimate a coverage figure.
5. When the owner names "the N tools" for a purpose and the count does not match, look in the project's decision files for trials (`docs/decisions/<tool>.md`) before you answer, then list the candidates with their state and ask which ones they mean.

## 4. Where each verification tool runs

Write this table into the project's specification file, so cards point at one place.

| Kind | Runs in | Limit |
|---|---|---|
| Scripted end-to-end test of the feature | Every development card | Read text and roles. No screenshots. |
| Scripted verdict tool (after its trial card passes) | Every development card | Only an explicit pass counts. |
| Scripted detector or linter for design | The design gate, on a saved copy of the rendered page | One run per page per gate. |
| Model review with a critique or audit skill | The design gate only, by the model chosen for design review | One review and one re-check. Text evidence only when the owner excludes vision models. |

- Development workers do not load the heavy review skills. They build from the specification.
- Restrict an audit skill to its audit when the project already has a design direction: add a local-scope section that forbids a new direction, new assets and file edits.
