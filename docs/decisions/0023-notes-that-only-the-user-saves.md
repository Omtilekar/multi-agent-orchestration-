# 0023. The agents remember notes that only the user saves

- Status: Accepted
- Date: 2026-12-25

## Context
Om wants the agents to have a memory (task 027). The chat remembers whole answers for 30 days (ADR 0011), and the home page learns from corrections
(ADR 0022). Neither knows lasting facts such as "Maria is my landlord". An agent that writes its own memory from mail could be fed: a stranger's mail could
plant a false fact that steers all later answers.

## Decision
- **Only the user saves.** They type a note on the Memory page, in an open mail, or in the chat with "Remember that ...". No agent has a tool for it.
- **A suggestion only on request.** In an open mail, a click asks the memory agent for a note on the sender. It lands in a text field, and nothing is saved until
  the user does it. Not for mail that the critic doubts. Such a note counts only for that sender.
- **Three kinds, and each agent gets only what it needs.** Notes on the user go to the sorting of mail, notes on a person to the sorting, summary and reply of mail
  from that person, notes on replies to the reply agent. The chat agent gets all. For a summary or a reply, a person must be noted by address, because
  anybody can use a name.
- **Never to an agent that searches or reads public sites.** Search words go to Google. So the planner, the news agents, the outside AI and the email and Slack
  agents of the chat get no notes.
- **Replies keep notes to themselves.** The model is told so. Code looks for telling words of a note in the draft, sends it back twice, and then warns the user.
- **Until the user deletes them,** or for a time that they choose. "Delete what is saved" deletes them, disconnecting Gmail does not: they are the user's
  own words, like the list of important people.
- **Apart from the corrections.** Those are about something that the AI made, end after 180 days and may train a model. Notes do neither.

## Consequences
- The memory grows only as much as the user cares for it.
- "Did my landlord write?" does not work in the chat yet: the agent that searches does not know who that is.
- An answer in the chat can repeat a note, and stays there until the chats are deleted.
- Corrected mails as examples did not help Bonsai to sort (ADR 0022), so notes may not either. `evals/memory.py` measures it, also whether they do harm.
