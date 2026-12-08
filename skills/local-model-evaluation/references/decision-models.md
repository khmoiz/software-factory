# Local decision models (System One style)

They take a `state` plus typed questions (`noul` yes/no, `choice`, `score`) and return a probability per option from one forward pass; they do not generate text. Most serve `POST /v1/systemone`, so one client covers them and a paid service (Jev) is a base-URL change.

| Model | Size | License | Runtime on Apple Silicon | Published scores |
|---|---|---|---|---|
| Mapika/decider-4b (v3) | GGUF Q8_0 4.5 GB, Q4_K_M 2.7 GB | Apache 2.0 | llama.cpp + the repo's `decide_gguf.py` readout and `decider_config.json` temperatures | #1 on JevBench v1.4.2 (above Jev 1.13) |
| StartLux-Decision v1.1 4B Instant | GGUF Q8/Q4, MLX 8/4-bit | CC BY-NC (non-commercial) | stock llama-server with one slot, no context checkpoints, large micro-batch + `StartLuxLabs/StartLux-Decision` package | strong on Decision Index 0.3 for its size |
| StrandsAgents/strands-decider-E4B-gemma4 | LoRA on Gemma 4 E4B | Apache 2.0 | `pip install strands-decider` from its git `main` (Gemma 4 support) | JevBench public 81%, ECE 0.037 |
| hindsight-ai/hs-decide-1-flash | 0.8B, ~1.6 GB | Apache 2.0 | `serving[server]` package, `hindsight-decision-serve-transformers` (Python 3.12+) | tuned for memory judgements |
| perplexity-ai/pplx-decider-flash v1.2/1.3 | Qwen3.5-4B | Apache 2.0 | access request; GGUF needs a protocol-v3 runtime (stock llama-server is v1); community MLX 4-bit unverified | Decision Index ~72.5 |
| kakaocorp/kanana-2-v-decide-3b | 3B | custom Kakao license | Transformers + stdlib server | high Decision Index + vision |

Notes:
- Leaderboard ranks shift often; recheck the JevBench releases page before choosing.
- Small decision models are sensitive to option order; keep each task's original order.
- Install each runtime in its own venv (`uv venv --python 3.12`) under the bench folder; mark a model NOT RUN on a runtime failure instead of patching vendor code.
