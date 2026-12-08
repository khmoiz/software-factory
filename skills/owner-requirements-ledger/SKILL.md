---
name: owner-requirements-ledger
description: Use when the owner sets a requirement. Log, track status.
version: 1.0.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [requirements, status, owner, planning]
    related_skills: [pr-review-gate, loop-work, asd-ste100]
---

# Owner requirements ledger

## When to Use
- The owner states a requirement, a scope rule or a standing preference in chat.
- The owner asks to recall requirements or for progress on them.
- Before planning, briefing a worker, ruling on a review, or writing a status report.

The owner's requirements live in ONE file: `~/hermes-outputs/REQUIREMENTS.md`. It is the source of truth for what the owner asked, not chat summaries and not memory. A global base note points to it (`base recall REQUIREMENTS`; written with `base learn -g --type commitment --domain owner --text "..."`). When the owner asks to put a rule "in base memory", use `base learn` (memory notes), not only `base decision log`.

## Always
1. Read the file before planning, briefing, reviewing or reporting status. Align the work to it.
2. A new requirement in chat (even a side remark like "caffeinate as well" or "leave X alone") gets its own row at once: id, time asked, the owner's words (short), status, updated time, evidence / next step.
3. Never merge, summarize or compress rows. One requirement, one row. Update status and the `updated` time in place when something changes; a dropped or reversed item stays as a row with its status.
4. Status values: open, in progress, done, done (gap), blocked (owner), dropped. Evidence names a checkable handle (PR or issue URL, file path, command output), never "should work".
5. When the owner agrees a direction (a rule, a metric, a standing policy), record it in BOTH places in the same turn and link them: the row says "owner agreed at <time>" and names the base decision slug; the base decision text ends with `Spec: ~/hermes-outputs/REQUIREMENTS.md R<n>`. Also add "see R<n>" to older rows the new one qualifies (a floor that is now paired with a quality rule), so neither row reads alone. Then search the decision back to confirm it was written.
6. While the owner is away with permission to decide, log each decision as one line in `~/hermes-outputs/DECISIONS-AWAY.md`: time | decision | why and evidence | who reviewed or debated it. Owner-only items (held repos, guards and hooks, data loss, new secrets or tokens) are parked there as `PARKED for owner`, not done. A self-steer cron that acts while the owner is away reads this file and the requirements file each run, and skips any PR or issue a recent subagent transcript already names, so it does not duplicate live work.
7. When an action contradicts a row (a pause, a scope rule such as "no work on repo X"), steer running subagents at once (`delegate_task action=steer`) and record the steer in the row.

## Rebuild or audit the list
- Build it from the owner's own messages, never from a compaction summary: summaries lose side remarks and reorder events (a "pause" later followed by "continue" looks unfollowed).
- Pull them from the session db, filtering out gateway and tool messages:
  `sqlite3 -readonly ~/.hermes/state.db "select datetime(timestamp,'unixepoch','-5 hours'), replace(substr(content,1,400),char(10),' ') from messages where session_id='<id>' and role='user' and content not like '[ASYNC DELEGATION%' and content not like '[IMPORTANT: Background%' and content not like 'Cronjob Response%' and content not like '%INTERNAL NOTIFICATION%' order by timestamp"`
- Before saying "I did not follow X", check the later messages: the owner may have reversed it.

## Status reports
- "Recall my requirements and their progress": one table row per requirement with the current status and evidence, then the open items in priority order. Check live state first (PR state, running processes such as caffeinate, board status) rather than repeating the file.
- Say plainly what is not verified and why (for example a guard blocks reading a pinned file).
- Name no internal mechanism the owner did not set up (a guard re-pin, a card id, a phase code) without one plain sentence on what it is and what, if anything, the owner must do. Unexplained jargon in a status reply comes back as "?? What?" and costs a round trip.
- For every "in progress" or "done" row, re-check the evidence the same turn (PR state, `pgrep`, the file count) instead of carrying the last status forward.

## Pitfalls
- base global tier: the global flag goes on the subcommand group, not the leaf, and for decisions it is the long form: `base decision --global log ...` and `base decision --global search --keyword ...` (`base decision log -g`, `log --global` and `base decision -g log` all fail). `base learn -g --text ...` for memory notes. Outside a `.base/` workspace a plain `base decision log` fails. A workspace search without the flag does not show global notes; `base recall` does. Run `base decision --help` once if a flag errors, instead of guessing.
- A long-running helper the owner asked for (caffeinate) can die silently: check it is running (`pgrep -lf`) before reporting it done, and restart it in the background.
- An owner request repeated word for word means the first answer missed it: re-read the literal words ("base mem" means base memory notes, `base learn`), do exactly that, and update the row's evidence.
- Things the agent's notes list but the owner never mentions (an old board, a stale project) are not requirements: ask or drop them; do not present them as owner decisions.
- A scope hold on a repo ("no work on X except alignment") still lets a running investigation READ that repo's data, but every fix goes to the shared repo (software-factory) as a change or a written proposal. Steer at once, and after the run check the held repo's `git status` and file times for changes.
- A review finding that needs work in a held repo is a ruling, not a blocker: record it as out of scope with the reason, and keep an honest placeholder ("no date") until the hold lifts.
