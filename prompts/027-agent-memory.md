# 027: A lasting memory for the agents

Status: in progress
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
- [ ] Measured with Bonsai: `evals/memory.py`
