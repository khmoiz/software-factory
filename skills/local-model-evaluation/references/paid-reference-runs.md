# Paid decider reference runs (Luna, Jev)

Run the same items (one JSONL row per item: `id, family, state, question{type noul|choice|score, instructions, criteria}, gold`) through the paid deciders as the reference for local models. Keep one client per provider in the bench folder, resumable (skip ids already in the output file) and capped.

| Provider | Endpoint | Model | Price | Request shape | Answer shape |
|---|---|---|---|---|---|
| OpenAI Decisions | `POST https://api.openai.com/v1/decisions` | `gpt-6-luna` | $0.10 per 1M input tokens, output free | `{model, input, questions:[...]}`; types `predicate` (yes/no), `choice` (`choices:[{value, description}]`), `score` (`levels:[{label, description}]`) | `answers[i].probability` / `.choice` + `.probabilities` / `.score` |
| TypeSafe System One | `POST https://api.typesafe.ai/v1/systemone` | `jev-1.14.0` | $0.042 per 1M input tokens, output free | `{model, state, questions:{name: {type noul|choice|score, instructions, criteria}}}` | `answers.<name>.noul` / `.choice` + `.probabilities` / score `.probabilities` keyed by level index |

Conversion System One -> Luna: noul -> predicate with the yes/no criteria appended to the instructions as "True when / False when"; choice criteria dict -> `choices`; score criteria "label: description" strings -> `levels`. Noul tie at 0.5 counts as "no" (JevBench scoring).

Cost: a typical loop item is 200-1,000 input tokens, so 160 items cost about half a cent on Luna and less on Jev; JevBench public (231 tasks) is roughly 200k tokens. Record `usage.input_tokens` per item and sum it; stop the run when the running total reaches the cap. A 402 (credits) or 429 (quota/rate) ends the run; never retry in a loop.

The local System One servers (StartLux, Strands, hs-decide) accept the same request as TypeSafe, so one client covers them with a base-URL change.
