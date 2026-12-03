# Apply fill cards on the loop (job-hunter)

Apply rules (keyed answers, resume prep, platform-on review, platform quirks) live in skill `job-apply` sections 0-3 and 7. Loop mechanics for fill cards (model_override dropped after release, comment wakes the orchestrator, duplicate orchestrator cards, decisions as `[{topic, answer}]`) live in `operations.md`. This file keeps only what is specific to running fill cards through the loop.

- Before releasing a fill card, run the keyed-answer check for each unfilled required field of its postings (pkey(label) vs stored keys; `job-apply/scripts/add_answer.py` with answer `-` tests one label). A release without it costs one worker run per missing answer.
- A worker's "no postings left" usually means the queue hides postings with old resumes (`resume_pages`); read the dry-run reasons before believing it.
- Prep cards the orchestrator makes without a packet cannot complete (G2). Write the override JSON with write_file first, then `loop record <id> <json>`, then `hermes kanban complete <id> --force` in a separate command: the guard refuses a whole shell command that contains a blocked `complete`, so a combined line never runs its earlier steps.
- Wrong legal or salary output found on a live fill card: add the routing file (e.g. `tools/apply_kit.py` + its test) to the card body and a packet revision. This is the live-card exception to "finish on the starting spec".
- A fill card sent to review carries the reviewer's job explicitly: compare each final page PNG with fill.json and stored answers; the platform-on gate counts only reviewer verdicts.
