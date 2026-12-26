# 036: Search by meaning over mail, Slack and notes

Status: in progress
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
- [ ] No text of a mail or message is in the database, tested
- [ ] Off until the user switches it on. Switching it off, disconnecting an account and "Delete what is saved" delete the index
- [ ] An order to an AI in a mail or message does not reach the search agent, or comes with a warning
- [ ] Every answer names its sources, and says so if nothing was found
- [ ] ruff, mypy, pytest green
- [ ] Measured with the real models: `evals/search.py`

## Completion report
