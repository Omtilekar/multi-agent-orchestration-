# 027: A lasting memory for the agents

Status: done
Branch: claude/project-thread-f9ecy0 (on top of task 026)
Milestone: asked for by Om, outside the roadmap

## Goal
The agents know what the user wants them to remember: what matters to the user, who is who, and how replies should sound. The user sees, corrects and
deletes all of it on one page. Everything stays on the PC.

## Scope
- In: the table `notes`, `harness.memory.notes`, the Memory page, a field for a note in an open mail, a suggestion on request (`harness.agents.remember`),
  "Remember that ..." in the terminal chat, `evals/memory.py`.
- Out: saving anything without the user, notes for agents that search or read news, notes from Slack, the briefing and `--reply` in the terminal.

## Acceptance
- [x] A note reaches only the agents that need it, and none that searches or reaches public sites
- [x] No mail can save or change a note
- [x] Notes can be changed, deleted, limited in time and switched off, and "Delete what is saved" takes them too
- [x] ruff, mypy, pytest green
- [x] Measured with Bonsai: `evals/memory.py`

## Completion report
- **Changed:** the table `notes`, `memory/notes.py`, `agents/remember.py`, `agents/unconcerned.py`, `api/home/memory.py`, and the agents that get notes.
- **Measured** in four rounds with Bonsai, only made-up mail. Notes in the sorting prompt helped with what matters to the user (9 to 10 of 14, 8 without), but not with what the user has
  given up. The new relevance agent does that. Its first version also ruled out important mail, so it now asks about the notes first. Last run: 22 of 24 and 30 of 33 right, without notes 12 and 28.
  No reply gave a private note away (0 of 4), and all 4 suggestions were right.
- **Also fixed:** a reply said the same twice, such as "Yes, Monday works. Monday works."
- **Open:** real mail, and notes in the search of the chat, the briefing and `--reply`.
