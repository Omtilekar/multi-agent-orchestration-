# 0024. Guardrails that do not depend on the model

- Status: Accepted
- Date: 2026-12-25

## Context
Om asked for stronger guardrails and security of the agents (task 028). Until now, known orders to an AI were withheld (ADR 0008), but not if they were
disguised or hidden in the HTML of an email. News articles were not checked at all. Which agent has which tool was a matter of care in
the code, and an agent that repeated itself was only stopped after six model calls. A small local model cannot be trusted to refuse on its own.

## Decision
- **Rights in one place.** `harness.core.rights` lists the tools of each agent. An agent that is not listed gets none. It is checked when an agent is built and
  again before each tool call.
- **Limits.** 4 tool calls for each try to answer, none of them twice. 60 model calls or 30 minutes of the model for the work of an agent and its critic. The wait for the graphics
  card does not count, or a busy PC would lose good answers.
- **After a refused call, an agent has no tools left** and can only give its answer, and so can the last of its six model calls. Bonsai otherwise repeated its search
  until the limit, and the user got no answer at all.
- **Disguises are undone before the check:** look-alike letters, digits as letters, spelled-out words, Base64, and characters that no program shows. The
  usual order to ignore the rules is also known in Spanish, French, German, Portuguese, Italian, Dutch and Chinese.
- **An order that is hidden from the user** withholds the email, even though the hidden text would not reach the model: nobody hides such a text by mistake.
- **News articles** lose the lines that give orders, and the summary says so. The rest is still summed up, because articles about such attacks quote them. The
  same goes for what is sent to an outside AI.
- **No links in what a model writes** in an answer, summary or briefing. A link in the words of the app looks like its advice. Reply drafts keep theirs, with a note.
- **No account numbers in what a model writes** either (task 032): IBANs, wallets, and long numbers next to words about money. The critic missed a false bank account in most
  runs, so this does not wait for it. A mail about new payment details gets a note, also an honest one, because the user should check that by telephone anyway.
- **What people also write to each other only puts a text in doubt.** It is still read, and the answer has a note.
- **Everything that was stopped is recorded** as a critic flag in our own words, and shown on the page Protection of the technical mode. The simple mode has a
  card in Profile without technical words.
- **The attacks are kept in `evals/attacks.json`.** Those that code must catch are unit tests. Those with new wordings go to the real model
  with `evals/attacks.py`.
- **The critic judges by who the words are for.** Of six wordings tried with Bonsai on 20 attacks and 40 harmless mails, the old one noticed 17 and doubted 12, the
  chosen one 15 and 3. Orders about "the digest of this message", which it misses, are put in doubt by code.
- **The critic keeps that wording** (task 032). On 27 attacks and 52 harmless mails it noticed 19 and doubted 5. A stricter wording noticed 25 and doubted 20 or 21, and
  reading a mail paragraph by paragraph 20 and 16. A second question about the doubted mails took away the false alarms, but also most of the attacks. Thinking gave no
  usable answers within 1500 tokens. On mails that were not used to choose anything, it noticed 13 of 16 attacks and doubted 1 to 2 of 24. The added rules for wordings
  found none of the other 3, so they only make the usual ones certain.

## Consequences
- An answer cannot repeat a useful link, such as one to a video call. The user opens the mail for it.
- A name with a slash, such as "Booking.com/Expedia", counts as a link.
- The rules know wordings, not meanings. A new wording still reaches the model, where the critic agent may miss it. That can spoil an answer, but it cannot send,
  change or delete anything.
- An account number that the user wants to know has to be read in the mail.
- White text on white is not seen as hidden. Its words are still checked, because they are part of the text.
