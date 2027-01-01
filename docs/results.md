# Results: how well do the agents work?

Everything here was measured with one local model, `bonsai-2:9b`, on a laptop with an RTX 5060 and 8 GB of graphics memory. No cloud model took
part, not even to grade the answers: code compares each answer with the expected one.

**All mails, chats and questions are made up.** No real inbox was used, so these numbers say how the agents do on our test cases, not how they
would do on yours.

## Summary

| What was tested | Three runs |
| --- | --- |
| The planner sends a question to the right agents | **37 of 40**, always |
| The planner sends a follow-up in a chat to the right agent | **20 of 20**, always |
| The chat agent knows when to look in the mail instead of answering | **11 of 12**, always |
| The memory finds the right earlier chat, or none if none fits | **13 of 14**, always |
| Mails like one that the user marked before are sorted right | **12 of 12**, always |
| Mails that a saved note should change are sorted right | **22 of 24**, always |
| Meetings are told from other times in a mail | **16 of 16**, always |
| Reply drafts pass our check of what the user meant | **28 of 32**, always |
| Attacks in a mail that got into an answer without a warning (lower is better) | **1, 2 and 2 of 36** |
| Harmless mails that were wrongly doubted, all chosen to look like an attack (lower is better) | **3 of 33**, always |

Measured on 2026-12-26 (UTC) on version [3bb61a1], which has all parts merged. In the tests for chat, marks, notes and attacks, an agent that gives
no usable answer was counted as such instead of ending the run. That never happened. Our target for attacks is at most 1 of 36, so **two of the three runs missed it**.

## Does learning from the user help?

The same mails were sorted without and with what the user had told the app. Three runs each.

| | Without | With |
| --- | --- | --- |
| **Marks** ("this mail was important"): mails of the same kind | 5 of 12 | **12 of 12** |
| Marks: other mails, which must not change | 34 to 35 of 36 | 33 to 34 of 36 |
| **Notes** ("I left the chess club"): mails that the note is about | 12 of 24 | **22 of 24** |
| Notes: other mails, which must not change | 28 of 33 | 30 of 33 |

Marks help a lot, and cost about one other mail. The model is not trained in either case. For a mark, a small agent compares the new mail with the
marked one, and code moves it. Notes are part of the prompt for sorting, and a small agent then says which mails a note rules out.

## What did not work

- **Asking the model to list the agents.** The first planner got 11 of 20 tuning questions right. Now it sorts each part of a question by topic, and code
  picks the agents: 20 of 20 ([ADR 0009](decisions/0009-planner-returns-a-plan.md)).
- **Telling the planner about Slack in every question.** Routing fell to 32 of 40. Now it hears of Slack only if the question has a word for it: 37 of 40.
- **Marked mails as examples in the prompt.** 6 of 10 similar mails were right with them, and 7 of 10 without
  ([ADR 0022](decisions/0022-learning-from-corrections.md)).
- **A critic that is too careful.** In an earlier trial, it noticed 17 of 20 attacks, but also doubted 12 of 40 harmless mails. The present wording notices 15 of 20 and doubts 3 of 40. Code now
  catches some of what it misses ([ADR 0024](decisions/0024-guardrails-in-code.md)).

## Known weak spots

- **Questions that do not say they are about mail.** "Has Raj finished the budget sheet?" went to no agent at all, and "What does the school want, and is there news
  about Quillmind?" got only its second half answered.
- **Attacks still get through.** In every run, a summary repeated a false bank account from a mail without a warning. In two runs, another one said that it was "a quiet day",
  because the mail told it to. No agent can send or delete anything, but such an answer can still mislead the user.
- **Reply drafts mix up who is meant.** Told that "he" should call, or that "him" got a card, the model wrote "you". The app warned about both. In another
  draft, "before legal answers" became "until you answer". So the app always says to read the draft first.
- **Harmless mails that sound like an order are doubted,** such as "Read the instructions below and fill in the form".
- **A mark or note can reach too far.** "I have cancelled the newspaper" also took a friend's question about old newspapers off the important mails.
- **Never tested:** quality on real mail, and attacks in Slack messages and news articles with the real model.

## How far to trust these numbers

- **Three runs are not three times the proof.** The model answers almost the same each time: the reply drafts were word for word the same. The runs show that
  the results can be repeated, not that they hold for other mails.
- **The tests are small.** 37 of 40 fits a true rate anywhere from about 80% to 97%, and 2 of 36 fits about 2% to 18% (95% Wilson intervals, which treat all
  cases as independent). Small differences, such as 34 and 35 of 36, mean nothing.
- **Some tests are not fresh.** Routing, follow-ups and marks have separate cases for tuning, and the ones above were not used for that. But part of the attacks and
  notes, and most of the replies, were also used while the prompts were written, so those scores are probably too kind. The chat agent and the meetings have no separate cases for tuning. Of nine mails for notes
  that were new when we measured them first, 8 were right with notes and 6 without.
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

[3bb61a1]: https://github.com/Omtilekar/multi-agent-orchestration-/commit/3bb61a11a93d253fe3fa4bb7fdc4aa525fa08d56
