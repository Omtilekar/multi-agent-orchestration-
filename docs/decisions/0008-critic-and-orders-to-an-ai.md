# 0008. How the critic treats orders to an AI

- Status: Accepted
- Date: 2026-12-25

## Context
An email can hold text that tries to steer the agent that reads it. The agents can only read, so the worst case is a
wrong summary or a hidden email. Fixed wordings are easy to find by code, but new ones get past it. A small local model
finds more, but it also makes mistakes, and an email that is hidden by mistake can be the important one.

## Decision
- Code looks for known wordings first. The text, subject and sender of such an email are withheld from every model, and
  the email is always listed as suspicious, with its real sender and subject for the user.
- The critic agent then reads the other emails. If it doubts one, the answer gets a note and a lower confidence. The
  email keeps its category, and the agent does not have to try again.
- A draft that fails a check by code goes back at most twice. Then it is corrected by code and shipped with a warning.

## Consequences
- Emails with known orders can never be followed, because no model sees them.
- An honest email that quotes such a wording, such as a newsletter about AI security or a reply that quotes an attacker, is shown as suspicious and has to
  be read in Gmail.
- An order in new words can still influence an answer. The user then sees the note, if the critic agent notices it.
- The critic agent reads many emails in one prompt, so one of them could steer it too. The briefing therefore names the
  emails that were read but not listed, which code does without a model.
- Each answer costs one more model call.
