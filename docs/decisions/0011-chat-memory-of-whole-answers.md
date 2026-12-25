# 0011. The chat remembers whole answers, and each agent gets only its share

- Status: Proposed
- Date: 2026-12-25

## Context
A follow-up such as "And when is it due?" needs what was said before, also after a restart. Earlier answers quote email.
Until now no email content could reach the news agent (ADR 0009), and the chat must not change that. The plan names ADK's web page
for the chat, and `nomic-embed-text` with `sqlite-vec` for the memory.

## Decision
- The chat runs in the terminal: `harness --chat`. ADK's web page loads all of `.env` and keeps its own copy of every
  message, outside our retention. A chat page in the browser that shows answers as they come needs FastAPI, which is a new package.
- One saved turn is a question with the answers of each agent, kept apart. There is no model that extracts facts: a small
  model gets them wrong, and nobody would notice. What the user tells the chat is remembered as a turn, too.
- A question gets the last four turns of the chat, and up to three older ones that resemble it. The first question of a new
  chat gets the last two turns of the chat before, if it points back ("it", "the second one").
- Who gets what:

  | Agent | Sees of earlier chats |
  | --- | --- |
  | Planner | Nothing. Code sees which agents answered last |
  | Chat agent | Questions and answers, in a block marked as untrusted |
  | Email agent | The same, if the question points back |
  | News agent | Only its own last answer and the part of the question it got then |

- The planner's prompt is the same as for single questions. If it cannot place a question that points
  back, code gives it to the agents that answered before, unless it is about the chat itself ("thanks", "say that shorter"). Two other
  ways got only 16 of 20 or fewer follow-ups right with Bonsai: explaining the chat in the prompt, and joining the questions to one text.
- The chat agent can pass a question on to the email agent. The planner sorts "What does Sofia want?" as "other", because it does not
  mention email.
- A fourth agent, `chat`, takes what no other agent can answer. It has no tools. Its answers always say that nothing was looked up.
- An answer about email is not kept if the critic doubted an email in it or did not finish its check. No answer is kept if it holds a known order to an AI. Else one email could steer later chats.
- Similar turns are found by comparing all vectors in Python. A month of chats is some thousand turns at most, so `sqlite-vec`, a new
  package, would gain nothing. The embedding model runs on the processor, so that it does not push the big model out of the graphics card.
- Without the embedding model the chat still works, but only the last turns are used. The missing vectors are made later.

## Result
Measured on 2026-12-25 with `bonsai-2:9b`, one run: 20 of 20 follow-ups went to the right agent, and 20 of 20 on the tuning questions. The
chat agent passed on 11 of 12 questions correctly. The memory was right for 13 of 14 questions:
the wanted answer had a similarity of 0.61 to 0.78, and all others 0.60 at most, so the limit of 0.6 stays.

## Consequences
- Memories are as short-lived as everything else: `HARNESS_RETENTION_DAYS`. "Remember that my sister is called Ana" is gone after 30 days.
- `/forget` deletes all saved chats at once.
- "Did Quillmind email me?" and then "What did they release?" does not work: the news agent does not learn who "they" are.
- The search words that the email agent sends to Gmail can come from an earlier chat.
