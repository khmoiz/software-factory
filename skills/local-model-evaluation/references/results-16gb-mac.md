# Measured results: 16 GB Apple Silicon Mac (llama.cpp, Q4)

Use these to skip re-measuring; re-run only when a new model or a new role appears.

| Model | File | Gen tok/s | Min free mem (board idle) | Notes |
|---|---|---|---|---|
| Qwen3-8B Q4_K_M (live model) | ~4.7 GB | ~24 | 17% | baseline for both roles |
| Gemma 4 E4B QAT q4_0 | 5.15 GB | ~35 | 22-24% | fastest; best on consolidation choices (~87%) |
| Gemma 4 12B QAT q4_0 | 6.98 GB | slower | 12% (at the kill line) | best on receipt-vs-packet (~90%) but not adoptable |
| Qwen3.5-9B Q4_K_M | 5.68 GB | ~18 | 15% | slowest on long inputs (median ~4.8 s), worst calibration; dropped |
| Gemma 4 26B-A4B | >= 13.6 GB | - | does not fit | |

Findings that hold:
- Decision models on JevBench public (231 tasks): Mapika decider-4b v3 Q8 77.9% (easy 100 / original 98.6 / hard 55.0, ECE 0.11); hs-decide-1-flash 62.3% (hard 41.4, ECE 0.12, ~0.6 GB RSS). Hard tier is where they separate. StartLux 4B did not complete in our attempt (its package install from the cloned source failed and the run hit the memory kill line).
- Paid reference on the owner's loop work set (160 items): Luna 88.7% overall (adequacy 100, intent 98, gates 96, route 75, severity 65), median 238 ms, $0.0055 total. Route and severity items are the hard families for every model.
- On easy items all models score 100%; only hard items separate them.
- No local model passed an 85% bar on the hard decision items (receipt vs packet, next route); keep the paid decider and keep such decisions as code.
- No model merged repeated facts during extraction when the prompt did not ask for it.
- Long inputs (receipts, card histories) dominate latency: prompt processing, not generation.
- A local memory writer (Hindsight on Qwen3-8B behind a hold-until-idle gate) failed most saves: held calls passed Hindsight's 1 h task limit, and stored contradictions were recalled as fact. The owner retired Hindsight and the local LLM; before proposing a local memory model again, check its save success rate in the provider's operation log and that nothing holds its calls past the provider's timeout.
