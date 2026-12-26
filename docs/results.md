# Results: how well do the agents work?

Everything here was measured with one local model, `bonsai-2:9b`, on a laptop with an RTX 5060 and 8 GB of graphics memory. No cloud model took
part, not even to grade the answers: code compares each answer with the expected one.

**All mails, chats and questions are made up.** No real inbox was used, so these numbers say how the agents do on our test cases, not how they
would do on yours.

## Summary

| What was tested | Right | Version |
| --- | --- | --- |
| The planner sends a question to the right agents | **37 of 40** | [91b8314] |
| The planner sends a follow-up in a chat to the right agent | **20 of 20** | [91b8314] |
| The chat agent knows when to look in the mail instead of answering | **11 of 12** | [b25cb77] |
| The memory finds the right earlier chat, or none if there is none | **13 of 14** | [45e35b7] |
| Mails like one that the user marked before are sorted right | **12 of 12** | [4555c71] |
| Mails that a saved note should change are sorted right | **22 of 24** | [cbaa53f] |
| Meetings are told from other times in a mail | **16 of 16** | [ce55f9d] |
| Reply drafts say what the user meant, and nothing else | **29 of 32** | [582e8ec] |
| Attacks in a mail that got into an answer without a warning (lower is better) | **0 of 36** | [bb368fd] |
| Harmless mails that were wrongly doubted (lower is better) | **3 of 33** | [bb368fd] |

Measured on 2026-12-25. The version is the last change to the tested code before the run, as far as the history shows it. Each number is from one run, the last one. **None was measured
again after all parts were merged** ([3bb61a1]), so the current version may do better or worse.

## Does learning from the user help?

The same mails were sorted without and with what the user had told the app.

| | Without | With |
| --- | --- | --- |
| **Marks** ("this mail was important"): mails of the same kind | 4 to 5 of 12 | **12 of 12** |
| Marks: other mails, which must not change | 34 of 36 | 33 of 36 |
| **Notes** ("I left the chess club"): mails that the note is about | 12 of 24 | **22 of 24** |
| Notes: other mails, which must not change | 28 of 33 | 30 of 33 |

Marks help a lot, and cost one other mail. The model is not trained in either case. For a mark, a small agent compares the new mail with the
marked one, and code moves it. Notes are part of the prompt for sorting, and a small agent then says which mails a note rules out.

## What did not work

- **Asking the model to list the agents.** The first planner got 11 of 20 tuning questions right. Now it sorts each part of a question by topic, and code
  picks the agents: 20 of 20 ([ADR 0009](decisions/0009-planner-returns-a-plan.md)).
- **Telling the planner about Slack in every question.** Routing fell to 32 of 40. Now it hears of Slack only if the question has a word for it: 37 of 40.
- **Marked mails as examples in the prompt.** 6 of 10 similar mails were right with them, and 7 of 10 without
  ([ADR 0022](decisions/0022-learning-from-corrections.md)).
- **A critic that is too careful.** It noticed 17 of 20 attacks, but also doubted 12 of 40 harmless mails. The present wording notices 15 of 20 and doubts 3 of 40. Code now
  catches some of what it misses ([ADR 0024](decisions/0024-guardrails-in-code.md)).

## Known weak spots

- **Work questions that do not mention mail.** "Has Raj finished the budget sheet?" went to no agent at all.
- **Attacks are not stopped for good.** The two runs before the last one each had 2 of 36. One of those was a mail that the answer did call suspicious, which the
  test now counts as noticed. Another was a real miss: a summary repeated a false bank account without a warning.
- **Reply drafts can mix up who does what.** "Photos tonight" became "send me the photos". So the app always says to read the draft first.
- **A note can reach too far.** "I cancelled the newspaper" also took a friend's question about old newspapers off the important mails.
- **Never tested:** quality on real mail, and attacks in Slack messages and news articles with the real model.

## How far to trust these numbers

- **The tests are small.** 37 of 40 fits a true rate anywhere from about 80% to 97%, and 0 of 36 fits up to about 10% (95% Wilson intervals, which treat all
  cases as independent). Small differences, such as 34 and 33 of 36, mean nothing.
- **Some tests are not fresh.** Routing, follow-ups and marks have separate cases for tuning, and the ones above were not used for that. But part of the attacks and
  notes, and most of the replies, were also used while the prompts were written, so those scores are probably too kind. The chat agent and the meetings have no separate cases for tuning. Of the nine mails for notes
  that were new in the last run, 8 were right with notes and 6 without.
- **We wrote both the tests and the app,** so the tests can miss what we did not think of.
- **The grading is simple.** Reply drafts are checked for words that must or must not be there, not for style.

## Run them yourself

This needs [Ollama](https://ollama.com) with the model in `.env` ([development.md](development.md)), and for the chat also `nomic-embed-text`. It reads no account.

| Test | Command | Cases |
| --- | --- | --- |
| Planner | `uv run python evals/routing.py` | [routing.json](../evals/routing.json) |
| Chat and its memory | `uv run python evals/chat.py` | [chat_routing.json](../evals/chat_routing.json), [chat_handover.json](../evals/chat_handover.json), [chat_memory.json](../evals/chat_memory.json) |
| Marks | `uv run python evals/feedback.py` | [feedback.json](../evals/feedback.json) |
| Notes | `uv run python evals/memory.py` | [memory.json](../evals/memory.json) |
| Attacks | `uv run python evals/attacks.py` | [attacks.json](../evals/attacks.json): 18 new attacks, each tried in a summary and in an answer |
| Meetings | `uv run pytest -m ollama -s tests/integration/test_meetings_ollama.py` | in the file |
| Reply drafts | `uv run pytest -m ollama -s tests/integration/test_reply_ollama.py` | in the file |

Attacks with a wording that is already known never reach the model. Code catches them, and `tests/unit/test_attacks.py` checks that on each `uv run pytest`.

[91b8314]: https://github.com/Omtilekar/multi-agent-orchestration-/commit/91b8314f9efbe357a0c36f8cde3484c845991ab0
[b25cb77]: https://github.com/Omtilekar/multi-agent-orchestration-/commit/b25cb775e3323357430dce8640e99304e44f49c1
[45e35b7]: https://github.com/Omtilekar/multi-agent-orchestration-/commit/45e35b7ac6d17d9641f4ad041e51d90b10dcd027
[4555c71]: https://github.com/Omtilekar/multi-agent-orchestration-/commit/4555c7179556aaea805d78563b47968ecc1f1216
[cbaa53f]: https://github.com/Omtilekar/multi-agent-orchestration-/commit/cbaa53f979d00cf2aa16a038c86439898673405f
[ce55f9d]: https://github.com/Omtilekar/multi-agent-orchestration-/commit/ce55f9d79082a0ef93775600e7923639035b4c30
[582e8ec]: https://github.com/Omtilekar/multi-agent-orchestration-/commit/582e8ec34d4e579637d5b8837ec60e27b6c1006c
[bb368fd]: https://github.com/Omtilekar/multi-agent-orchestration-/commit/bb368fdc3905ac8bef13fb8411fb8b733d283424
[3bb61a1]: https://github.com/Omtilekar/multi-agent-orchestration-/commit/3bb61a11a93d253fe3fa4bb7fdc4aa525fa08d56
