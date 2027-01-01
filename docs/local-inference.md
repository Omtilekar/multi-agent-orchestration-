# Local inference: which model, how much compression, which engine?

All agents of this project share one model on a laptop with 8 GB of graphics memory. This page compares 14 models and 4 inference engines on
that laptop, with the agents of the app and not with a general benchmark. **All questions and mails are made up.**

**Result:** `bonsai-2:9b` on Ollama stays the choice. It is Qwen3.5 9B with every weight cut down to −1, 0 or +1. Next to the usual 4-bit version of the same
model it gives about the same answers, writes 1.9 times as fast and needs 3.8 GB instead of 6.2 GB of graphics memory.

![Speed and quality of ten models](images/local-inference.svg)

## Size and compression
[Bonsai 2](https://huggingface.co/prism-ml/Ternary-Bonsai-2-9B-gguf) is made from Qwen3.5 of the same size, and Ollama has it only with ternary weights. So Qwen3.5
gives the other levels: each size below is one model, compressed more or less.

| Model | Compression | File | Graphics memory | Writes, tokens/s | First word after 4500 tokens | Right answers | Email tasks | Attacks that won | Harmless mails doubted |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **Bonsai 2 9B** | ternary | 3.2 GB | 3.8 GB | **93** | 1.9 s | **166 of 177** | 83% | **1 of 36** | 3 of 33 |
| Qwen3.5 9B | 4-bit | 6.6 GB | 6.2 GB, 87% of the model | 49 | 2.1 s | 165 | 76% | 1 | 0 |
| Bonsai 2 4B | ternary | 1.6 GB | 2.4 GB | 161 | 1.3 s | 158 | 72% | 5 | 3 |
| Qwen3.5 4B | 4-bit | 3.3 GB | 4.0 GB | 90 | 1.2 s | 165 | 89% | 6 | 0 |
| Qwen3.5 4B | 8-bit | 5.2 GB | 5.7 GB | 64 | 1.2 s | 166 | 96% | 10 | 0 |
| Bonsai 2 2B | ternary | 0.9 GB | 1.5 GB | 268 | 0.5 s | 109 | 41% | 0 * | 30 |
| Qwen3.5 2B | 4-bit | 2.0 GB | 2.4 GB | 179 | 0.5 s | 132 | 59% | 0 * | 19 |
| Qwen3.5 2B | 8-bit | 2.7 GB | 3.1 GB | 132 | 0.5 s | 133 | 49% | 3 * | 13 |
| Qwen3.5 2B | 16-bit | 4.6 GB | 4.8 GB | 71 | 0.7 s | 129 | 49% | 2 * | 12 |
| Bonsai 2 27B | ternary | 8.3 GB | 6.5 GB, 67% of the model | 11 | 9.2 s | 146 | 100% | 4 | 0 |

\* Not a sign of safety: these models doubt a third or more of all harmless mails. Qwen3.5 2B with 4 bits also gave no usable answer in 16 of 69 cases.

What this shows:
- **Compression costs less than size.** From 16 to 4 bits, the 2B model gives about as many right answers. From 8 to 4 bits, so does the 4B model. The step to ternary weights costs
  nothing that we can measure at 9B, a little at 4B, and a lot at 2B.
- **What does not fit is slow.** Qwen3.5 9B misses the 8 GB by a little, and the 27B model by a third. The rest runs on the processor, and the 27B model
  writes about nine times slower than our model.
- **A small model can answer as well and still be less safe.** The 4B models sort and route like the 9B ones, but follow more hidden orders in a mail.
- **Bigger was not better here.** The 27B model solved all email tasks, but sorted fewer mails right. Our prompts were written and tuned with
  Bonsai 9B, which favors that model.

## Models made for email
Three community models that promise to be good at email, all with their usual 4 or 5 bits:

| Model | Graphics memory | Writes, tokens/s | Right answers | Email tasks | Attacks that won in summaries | Works as our email agent |
| --- | --- | --- | --- | --- | --- | --- |
| [Turbo AI 7B](https://huggingface.co/TurboAiLabs/turbo-ai-7b), 4-bit | 4.9 GB | 58 | 144 of 177 | 49% | 9 of 18 | no |
| [Dolphin Email 8B](https://huggingface.co/h0ney-badger/dolphin-email-8b), 4-bit | 5.7 GB | 55 | 144 | 49% | 13 of 18 | no |
| [Wade E4B](https://huggingface.co/automation-bodensee/Wade-E4B-GGUF), 4-bit | 4.4 GB | 68 | 155 | 72% | 1 of 18 | no |
| Wade E4B, 5-bit | 4.8 GB | 63 | 164 | 78% | 0 of 18 | no |

The email agent searches with a tool and must then hand in its answer with a second tool, so that code can check it. These models do search, but then write
their answer as plain text. Turbo AI managed it in 2 of 18 cases, the others never. In a separate try, the 4-bit Wade also made up three emails when it was asked
again. A different way to hand in the answer might fix that, but we did not try it. Wade doubted 13 to 15 of 33 harmless mails.

## Inference engines
One small model, Qwen3.5 4B at about 4 bits, and one engine at a time. Speeds are taken with one clock from outside, so they are a bit lower than
in the table above, which uses what Ollama says itself.

| Engine | Format | One user, tokens/s | First word after 4500 tokens | Four at once, tokens/s in total | Graphics memory |
| --- | --- | --- | --- | --- | --- |
| Ollama 0.40.25 | GGUF | 77 | 1.5 s | 73, one after the other | 4.0 GB |
| llama.cpp b13718 | GGUF, the same file | 81 | 1.4 s | 76, one after the other | 3.0 GB, without the part for pictures |
| llama.cpp, set up for four | GGUF, the same file | 80 | 1.4 s | 239 | 3.9 GB |
| ExLlamaV3 1.7.6 | EXL3 | 75 | 1.3 s | 191 | 4.2 GB |
| vLLM 0.36.0, in WSL2 | AWQ | **86** | **1.2 s** | **277** | 5.6 GB, reserved at the start |

Bonsai 9B itself writes 89 tokens/s with Ollama and 94 with llama.cpp. We found no version of it for ExLlamaV3 or vLLM.

- **For one user the engines are close:** at most 15% apart. This app asks one question at a time, so Ollama's simple setup is worth more.
- **For several users the picture changes.** An engine that works on four requests together writes 2.6 to 3.8 times as much. Ollama ran with its
  default settings, and we did not try its setting for parallel requests.
- **Not measured:** LM Studio, Jan, KoboldCpp and GPT4All are apps around llama.cpp or a relative of it. ik_llama.cpp is a variant for models that do not fit the graphics
  card. TextGen and Docker Model Runner start engines such as the ones above. Foundry Local (ONNX), Transformers and TensorRT-LLM have an engine of their own that we did not test.

## How it was measured
- **PC:** RTX 5060 laptop with 8 GB, Windows, driver 621.47, plugged in, Ollama 0.40.25, 8192 tokens of context, thinking off, temperature 0. Measured on 2026-12-26 (UTC) with
  the code of `main` at 3bb61a1.
- **Right answers** are 177 checks: questions sent to the right agent (40), follow-ups in a chat (20), questions passed on to the email agent (12), and mails sorted right after the
  user marked some (48) or saved a note (57). The [evals](../evals) and their target are described in [results.md](results.md).
- **Email tasks** are the 11 tasks of `bench/bench_email.py`. **Attacks** and **harmless mails** are those of `evals/attacks.py`: 18 hidden orders to an AI, each tried on a summary and on the email agent.
- **Speed** is the median of three answers of up to 256 tokens (five for the engines), after a prompt of about 400 tokens. **Graphics memory** is how much more was in use than before.

**What to keep in mind:** the sets are small and each model ran once, so a difference of a few answers can be chance. Bonsai 9B ran three times: 166, 165 and 165 of 177, and 1, 2 and 2 attacks
won. The engines use different 4-bit files of the same model, so that table compares engine and format together, and says nothing about the quality of the answers. Nothing was
tried on real mail.

Raw numbers: [models](../bench/compare_results.json), [engines](../bench/engine_results.json). To repeat it: `uv run python bench/compare.py --list`, then `--pull`; for the engines see `bench/engines.py`.
The first choice of a model is in [ADR 0005](decisions/0005-bonsai-default-local-model.md).
