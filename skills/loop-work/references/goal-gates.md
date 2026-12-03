# Gate the goal, not the proxy

Every feature card's acceptance includes one check of the feature's real goal, done by a reviewer on the real output, not only scores and lint gates.

- Resume generator goal: "would a recruiter for this posting shortlist this resume?" Read on the rendered page against the posting: skills lines specific and full, title fits the posting, one change that would make it stronger. A "no" fails the card whatever the scores say.
- When you vision-check output, ask the goal question, not only "any defects". A layout-only question passed resumes whose skills were gutted.
- Form answers and essays: the goal check is "does each answer fit the question asked, and would a recruiter call after reading it?". Keyword routing plus mocked-model unit tests pass while a canned answer lands on an open question or the model returns empty or dry prose; the card's acceptance names that semantic check and one real-model smoke run on real questions.
- When the owner finds a defect the board passed, report how planning and review missed it, then fix the spec and the gate as well as the code.

Use graphify first, then inspect actual files. A `contains` edge is not a call edge; a missing edge alone is not proof of no call. Reuse the GUI's existing backend review and verdict flow before building another reviewer. Trace artifact writers and GUI readers.

Treat app decisions as core acceptance. Trace each GUI command to its stored key, queue filter and final submit guard. Test Hold → exclusion and Resume → eligibility through the real writer and reader; check applied, outcomes and overrides too. Similar field names on different records do not prove integration. No currently held jobs does not prove historical submissions were safe.

Keep deferred add-ons outside active fixes. Run focused deterministic tests first. Agree a representative set and stop condition before model-backed generation. Generate it once and review through the product flow; if it fails, show findings instead of silently starting another generation loop.

## Review output in the Jobhunter app (CDP)

The owner reviews in the app, so the goal read happens there, with screenshots posted as `MEDIA:` lines.

1. Start the app as a long-lived background process with its log in a file and no line-matching watch (a watch list passed as one string matches every character): `cd app && PATH=/opt/homebrew/opt/node@22/bin:$PATH npm run dev > <scratch>/jh-app.log 2>&1`. CDP is on `http://127.0.0.1:9333/json`; drive it with a small WebSocket script (Runtime.evaluate + Page.captureScreenshot at 1440x900) run by a modern Node.
2. Restart the app after any card changes `app/src/main` or `app/src/preload`: the renderer hot-reloads but the preload does not, so new `window.api.*` calls throw "is not a function", a false failure.
3. Open each job by its Jobs row attribute `[data-job-id="<id>"]`, never by company/title text: same-company rows with similar titles open the wrong job (often one already applied to).
4. Before judging a resume, compare the version the app shows with the newest `applications/<id>/versions/vN.pdf`: the app reads `career/state.json`, and a lost version record makes it show an old resume.
5. Vision: crop to the resume's skills block and ask the goal question per line (item fits its label, filler, duplicates). The viewer clips long lines at the right edge; that is the viewport, not a PDF defect. For any surprise, read `resume-content.json` before filing a card.
6. End-to-end test screens use invented data (placeholder resume, red image block): post them as proof of wiring only, never as the product review.

Keep layout checks, recruiter-fit checks and owner decisions distinct. Preserve meaningful skills and proven tools; ATS scores and item counts cannot substitute for the goal read.
