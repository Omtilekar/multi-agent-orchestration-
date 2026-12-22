# 0005. Use bonsai-2:9b as the default local model

- Status: Accepted
- Date: 2026-12-22

## Context
All agents share one local model on an 8 GB RTX 5060 laptop GPU, with about 6 GB for the model.
We ran five models on `bench/bench.py` (5 easy tasks), then the top choice and the previous test
model on `bench/bench_email.py` (11 harder, made-up email tasks). Thinking off, 4096 context, 3 runs:

| Model | Easy tasks | Email tasks | Tokens/s (easy / email) | VRAM MB (easy / email) |
| --- | --- | --- | --- | --- |
| `bonsai-2:9b` | 100% | 83% | 87.5 / 89.8 | 3513 / 3467 |
| `qwen3.5:9b` | 100% | 76% | 48.8 / 50.4 | 6369 / 6370 |
| `granite4.2:8b` | 100% | not run | 49.6 | 5733 |
| `maternion/mimo-v2.6:9b-instruct` | 100% | not run | 47.5 | 6334 |
| `lfm3:1.7b` | 94% | not run | 175.5 | 1271 |

## Decision
Use `ollama_chat/bonsai-2:9b` as the documented default in `.env.example`. `HARNESS_MODEL` stays
required: the code has no built-in fallback model. Speed and memory decide it. The accuracy gap
comes from 3 of 11 tasks, and repeat runs gave the same answers, so treat quality as about equal.

## Consequences
- 8192 context still fits fully on the GPU (3711 MB); `qwen3.5:9b` only fits 87% there.
- Keep thinking off by default: it made calls about 14 times slower. Ollama lets the model think
  unless told not to, so `LocalLlm` always sends the setting (`HARNESS_THINK`, default false).
- Both models failed the date and time zone task, so do that arithmetic in code.
- With thinking off it flagged a genuine security alert as phishing: do not act on that label alone.
- The first load took 33 s once, then 3 to 4 s in later runs.
- Both benchmarks are small. Revisit this choice when the eval suite exists.
