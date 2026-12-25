# 014: Chat with memory

Status: done
Branch: claude/project-thread-hy1mvf
Milestone: M4

## Goal
`uv run harness --chat` answers one question after the other. A follow-up such as "And when is it due?" works, also when it
refers to an earlier chat, and the memory survives a restart.

## Scope
- In:
  - A chat in the terminal, with a chat agent for what is about the chat itself.
  - Saved chat turns, found again by meaning with `nomic-embed-text`, deleted with all other old records.
  - Rules for what each agent may see of earlier chats.
  - An eval with made-up chats: routing of follow-ups, and finding the right memory.
- Out:
  - A chat page in the browser, answers that appear word by word, memories that are kept longer than other records.

## Files
- New: `src/harness/memory/chat.py`, `src/harness/agents/chat.py`, `src/harness/llm/embed.py`, `src/harness/storage/chats.py`,
  `src/harness/schemas/chat.py`, `evals/chat.py` with two JSON files, ADR 0011, tests
- Changed: `cli.py`, `agents/` (planner, dispatch, flow, email, news), `llm/`, `storage/database.py`, `core/retention.py`, docs

## Acceptance
- [x] A follow-up is answered with what was said before, tried with the real model on made-up mail
- [x] A new start of the command still knows earlier chats, tried with the real models
- [x] No email content from a chat reaches the planner, the news agent or a log
- [x] Old chats are deleted with all other old records, and `/forget` deletes them at once
- [x] Without the embedding model the chat still works and says what is missing
- [x] ruff, mypy, pytest green

## Completion report
- **Changed:** the files listed above, and `evals/chat_handover.json`. No new packages. Database schema 4.
- **Tested:** ruff, mypy and pytest (fakes, a stub Ollama and a real MCP server process). On Om's PC with `bonsai-2:9b` and made-up
  mail: 20 of 20 follow-ups routed right, 11 of 12 questions passed on correctly, and two whole chats.
- **Reviewed:** code-reviewer and security-auditor, no critical findings. Fixed: answers were kept although the critic's check had not
  finished, a saved answer could pose as something the user said, and a chat left open did not delete old rows.
- **Changed on the way:** the first two ways to route follow-ups got at most 16 of 20 right (ADR 0011).
- **After the merge:** `nomic-embed-text` is installed on Om's PC. 13 of 14 older chats were found, also after a restart. That test showed
  that the model can give the kind of sender as category and repeat it until the run ends. Fixed in a second pull request.
- **Not tried:** real mail in a chat.
