# 0022. The AI learns from corrections

- Status: Accepted
- Date: 2026-12-25

## Context
Om wants the local model to get better from regular feedback, and to be retrained once or twice a month at night (task 026). Retraining needs hundreds of
corrections, a graphics card and a way to run the result. Corrections can help from the first one if the model is told about them.

## Decision
- **Corrections are used at once, without training.** For summaries and replies, code finds the habit (`harness.agents.lessons`) and says it in our own words.
- **A mark counts for new mail of the same kind from the same sender.** Our first try, marked mails as examples in the prompt of the email agent, did not help: with
  Bonsai, 6 of 10 similar mails were right with them and 7 of 10 without. Now a small agent (`harness.agents.alike`) only compares, and code moves the mail.
- **No text of one mail reaches the reply to another.** A model that saw earlier replies as examples could copy a fact from them. Only a greeting to
  the same name and address, and a closing of a few words that went to two people, are used again word for word.
- **The word of the user beats the model** for the mail that they marked, but not for adverts and suspicious mail.
- **Few clicks:** important or not, and four words for a summary. A copied draft says enough by itself, so it has no buttons.
- **The texts are kept for a later training:** the summary or draft of the AI, and what the user made of it. So a copied draft is now stored, which it was not before.
  The mail itself is not stored.
- **180 days, at most 1000 entries.** 30 days, as for other records, would be too few for a training. The user can forget all of it, or switch it off.
- **On from the start,** because nothing leaves the PC and it does nothing until the user clicks. The page says so next to each draft.

## Consequences
- The database holds more private text than before.
- A mark says nothing about mail of other senders.
- With Bonsai, `evals/feedback.py` got 12 of 12 mails like marked ones right, and 4 to 5 without the marks. Of 36 others, 33 were right instead of 34.
- A small model can call two mails alike that are not: "Backup finished without problems" got the mark of "Backup finished with 3 warnings". `evals/feedback.py` measures that with mails that must stay as they are.
- A retrained model is a separate decision, for Om. A practice training on Om's PC with 60 made-up mails took 13 minutes and 4.2 GB of graphics memory, and taught a
  simple style. Ollama cannot run the result, so that needs llama.cpp, and answers were about a quarter slower.
