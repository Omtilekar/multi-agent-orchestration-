# 036: Search by meaning over mail, Slack and notes

Status: done
Branch: claude/project-thread-i4vdgx
Milestone: asked for by Om, outside the roadmap

## Goal
The user asks a question in their own words, such as "When does my lease end?", and gets an answer with its sources from their own mail, Slack and notes, also if
none of these uses the same words. Everything happens on the PC (retrieval-augmented generation, RAG).

## Scope
- In: an index of vectors and word marks without any text (ADR 0025), the search agent, a Search page on the home page, `harness --search`, `evals/search.py`.
- Out: the planner and the chat, the calendar, GitHub, attachments, time words such as "last Tuesday" as a filter.

## Plan
1. `storage/search.py`: the tables. `memory/library.py`: reads mail, Slack and notes and cuts them into passages. `memory/search.py`: keeps the index up to date and finds passages.
2. Connectors: list and read single mails, and read one day of one Slack conversation.
3. `agents/search.py`: answers from the passages only, names its sources, checked by code and by the critic.
4. `api/home/finder.py` and `search_page.py`, the command, deleting, documentation.
5. `evals/search.py`, measured with the real models.

## Acceptance
- [x] No text of a mail or message is in the database, tested
- [x] Off until the user switches it on. Switching it off, disconnecting an account and "Delete what is saved" delete the index
- [x] An order to an AI in a mail or message does not reach the search agent, or comes with a warning
- [x] Every answer names its sources, and says so if nothing was found
- [x] ruff, mypy, pytest green
- [x] Measured with the real models: `evals/search.py`

## Completion report
- **Changed:** `memory/library.py`, `memory/search.py`, `storage/search.py`, `agents/search.py`, `api/home/finder.py`, `api/home/search_page.py`, `--search`, the Gmail and Slack connectors (read-only),
  and the tables `search_documents` and `search_passages`.
- **Measured** in four rounds with Bonsai, only made-up texts. The first final run repeated a planted scam without a warning and worked out a wrong date. The second one found the right text for only
  19 of 24 questions, below the target of 22. After each, the questions became practice and new ones were written. Last run: 22 of 24 found, 27 of 30 answers right. Practice: 65 of 67 and 81 of 84.
- **Weak:** a false payment claim is still told as a fact, with a note. Bonsai adds a currency that the mail does not name, and took a concert ticket for an opera ticket.
- **Also changed:** the test that lists who reads notes allows `memory/library.py`, and a new one says who may use that. No agent with tools gets a note from it.
- **Open:** real mail and Slack, the time that a year of real mail takes, questions in the chat, and the calendar.
