# 0025. Search by meaning, with an index that holds no text

- Status: Accepted
- Date: 2026-12-26

## Context
Om wants to search mail, Slack and notes by meaning (task 036). Such a search needs an index of everything, and the usual ones keep a copy of the text.
Our rule is that the text of mail and messages is not kept (docs/security.md).

## Decision
- **Numbers instead of text.** For each passage of about 900 characters, the index keeps its vector from `nomic-embed-text`, keyed marks of its words, and the ID
  and time of the mail or the day of the conversation. When a passage is found, its text is read again from Gmail or Slack, and is in memory only.
- **Meaning and words together.** Vectors are weak at names and numbers. So the score is the similarity of the vectors plus a share for equal words, rare ones first.
- **Off until the user switches it on,** for 30, 90 or 365 days of mail and Slack. Adverts, spam, drafts and the trash are left out, and so is what holds a known order to an AI.
- **Notes help to find.** If a note fits the question ("Maria is my landlord"), the search is done once more with it. This search sends no words to Google, so ADR 0023 still holds.
- **The search agent has no tools.** It gets the best passages with a number each, and answers with the numbers that it used. Code fills in the sources, and
  checks numbers and dates in the answer. If nothing is alike, no model is asked.
- **A loose limit, and few passages.** A passage needs a similarity of only 0.55, because a limit of 0.6 found nothing for 3 of 24 questions. The agent says itself if
  nothing fits. It gets 5 passages at most: with 8, Bonsai mixed them up.
- **Payments always come with a note.** Bonsai repeats a false payment claim as a fact, and the critic misses some. So code adds a note if the answer or a mail that it uses is
  about paying to an account.
- **Its own page,** not the planner: the routing only just meets its target, and one more agent would make it worse.
- **No new package.** All vectors are compared in Python, as in ADR 0011.

## Consequences
- Search needs the internet, and takes a second longer. What was deleted in Gmail or Slack is not found any more.
- Google and Slack see which mails and days are read again, but not the question.
- A vector and word marks are not anonymous: somebody with the database file could guess topics and test for words. So the index is deleted with the switch, the
  account and "Delete what is saved".
- Slack gives at most the newest 200 messages of a conversation at once, so older ones are only found if the app ran at that time.
- Measured with Bonsai on 30 made-up questions that were not used for tuning: the right text is in the first three for 22 of 24 (equal words: 14), and 27 of 30 answers are right.
  Two earlier sets of 30 showed the mistakes above and became practice questions. On the 24 questions, vectors alone find as much as both together.
