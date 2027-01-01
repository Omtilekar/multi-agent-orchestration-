# A small model for easy work: does it help?

Many AI apps send easy tasks to a small, fast model and hard ones to a big one. We tried this with the agents of this project on a laptop with 8 GB of
graphics memory. **Everything the models read here is made up.**

**Result: not on this PC, so it is off.** A question got at most 0.8 seconds faster while both models were loaded, and 3 to 5 seconds slower after a pause,
because two models have to be loaded instead of one. Bonsai 9B does all the work unless `HARNESS_SMALL_MODEL` is set.

## Speed
Medians in seconds. "After a pause" means that no model is loaded, as Ollama leaves it after five minutes without work.

| | Bonsai 9B alone | with Bonsai 4B | with Qwen3.5 4B |
| --- | --- | --- | --- |
| Question, models loaded | 5.4 | **4.9** | 5.8 |
| Question, after a pause | **9.3** | 12.0 | 14.3 |
| Refresh of the mail, models loaded | **8.6** | 8.8 | 8.9 |
| Refresh of the mail, after a pause | **12.8** | 15.3 | 15.4 |
| Graphics memory in use, with Windows | **4.3 GB** | 6.6 GB | 7.6 GB |

An earlier run, in which the small model also had the two agents for notes and marked mails, gave the same picture: Bonsai 4B saved 0.8 s of a question and 0.3 s of a refresh with the
models loaded, and cost 4.4 s and 2.2 s after a pause. LFM3 1.7B, only in that run, saved 0.1 s and 1.1 s, and cost 1.5 s and 0.1 s. It gave worse answers, as the next table shows.

Why so little:
- **The easy work is short.** The planner takes 0.8 s of a question, and reading and checking the mail takes the rest. A model that writes twice as fast saves only a part of those 0.8 s.
- **Loading costs more than that.** Each start of the small model takes seconds. The home page refreshes once an hour, so its models are always unloaded by then.
- **Memory.** Bonsai 9B and Bonsai 4B fit on the card together. Qwen3.5 4B only just does: in both runs, Ollama threw it out after the first questions, and the next one took over 9 s.

## Right answers
Each easy agent alone, on the same questions and mails. Mail was always sorted by Bonsai 9B, as in the app.

| Work | Of | Bonsai 9B | Bonsai 4B | Qwen3.5 4B | LFM3 1.7B |
| --- | --- | --- | --- | --- | --- |
| Send a question to the right agent | 40 | 37 | 35 | **39** | 38 |
| The same for follow-ups in a chat | 20 | **20** | **20** | **20** | 18 |
| Tell meetings from other times in a mail | 20 | 17 | 15 | **19** | 17 |
| Pick the headlines that fit a question | 16 | 10 | 12 | **15** | 5 |
| Mails like those the user marked | 48 | 45 | **46** | 44 | 42 |
| Mails that a note of the user rules out | 57 | **52** | 45 | 45 | 43 |

- **Qwen3.5 4B was better at picking**, above all at headlines, where Bonsai 9B showed the whole list if nothing fitted. So a second model can be worth it for its answers, not for its speed.
- **All small models were worse with the notes of the user**, so that agent always stays with the main model. So does the one for marked mails, where nothing was gained.
- **Summaries of news** were tried too, and are not given to a small model. All models named the facts that we looked for, but reading the six summaries showed twisted ones: Bonsai 9B and 4B
  wrote that the X-ray program missed 31 broken ribs, when it had found 31 that doctors missed. Only Qwen3.5 4B got that right.

## How the choice works
`HARNESS_SMALL_MODEL=ollama_chat/<model>` switches it on, for the commands and the home page.

1. **The kind of work decides** (`harness.llm.model_choice`). Only the planner, the meetings agent and the one that picks headlines may use the small model. They pick a topic or a number from
   what code offers them, so a mistake is a wrong pick.
2. **What writes about mail or has a tool never does.** In the comparison of task 031, models of this size followed 5 to 10 of 36 hidden orders in made-up mails, and Bonsai 9B 1 or 2.
3. **The main model takes over** if the small one gives an answer that does not fit the schema, fails, or is not installed. A wrong answer in the right form is not noticed.

The trace of a run shows which model did each step.

## How it was measured
RTX 5060 laptop with 8 GB, Windows, driver 621.47, plugged in, Ollama 0.40.25, 8192 tokens of context, thinking off, temperature 0, on 2026-12-26. Other programs were open.
A question is one of three about made-up mail, through planner, email agent and critic. A refresh sorts 10 or 11 mails, compares them with marks and notes, and looks for meetings.
Three runs after a pause, nine with the models loaded. The answers are from the first run.

**What to keep in mind:** the sets are small and each model answered them once, so a difference of one or two can be chance. The prompts were written with Bonsai 9B. Nothing was tried on real mail.
Not tried: loading the small model ahead of time, or keeping both loaded all day, which would take 6 to 7 GB of graphics memory from other programs.

Raw numbers: [the speed table above](../bench/model_choice_speed.json), [answers and the earlier speed run](../bench/model_choice_results.json).
To repeat it: `uv run python evals/model_choice.py --small ollama_chat/bonsai-2:4b`.
