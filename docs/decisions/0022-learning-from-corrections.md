# 0022. The AI learns from corrections

- Status: Accepted
- Date: 2026-12-25

## Context
Om wants the local model to get better from regular feedback, and to be retrained once or twice a month at night (task 026). Retraining needs hundreds of
corrections, a graphics card and a way to run the result. Corrections can help from the first one if the model is told about them.

## Decision
- **Corrections are used at once, without training.** The email agent sees mails that the user moved as examples. For summaries and replies, code finds the habit
  (`harness.agents.lessons`) and says it in our own words.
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
- A small model can apply an example too widely. `evals/feedback.py` measures that with mails that must stay as they are.
- A retrained model is a separate decision, after a practice training on Om's PC with made-up mail.
