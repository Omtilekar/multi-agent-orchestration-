# 011: AI news over MCP

Status: in progress
Branch: claude/project-thread-egk0t1
Milestone: M6 (first part), asked for early by Om

## Goal
`uv run harness --news` shows the newest AI headlines. Om types the number of one to get a summary from the local model.

## Scope
- In:
  - A local MCP server with `list_headlines` and `read_article`, for eight fixed news sites.
  - A news agent that summarizes one article, without tools.
  - `--news`, also with `--fake` for made-up news.
- Out:
  - News in the daily briefing, and choosing news by a question (needs the planner, M2).
  - A setting for the list of sites.

## Files
- New: `src/harness/connectors/news/`, `src/harness/agents/news.py`, `src/harness/schemas/news.py`, ADR 0007,
  `tests/unit/test_news_connector.py`, `tests/e2e/test_news_command.py`, `tests/fixtures/news/`
- Changed: `src/harness/cli.py`, `pyproject.toml`, docs

## Acceptance
- [x] Headlines show without a model call
- [x] A summary is made only for a chosen headline, by the local model
- [x] Only the listed sites can be reached, also after a redirect
- [x] Nothing from the user or the harness is in a request
- [x] The model that reads an article has no tools
- [x] ruff, mypy, pytest green
- [ ] Headlines and a summary from the real sites on Om's PC

## Completion report
- **Changed:** the files listed above. New packages: `mcp` and `anyio` (ADR 0007).
- **Tested:** `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy` and `uv run pytest` (356 passed, 1 skipped on Linux), with
  a real MCP server process on made-up news and a stub Ollama.
- **Reviewed:** code-reviewer and security-auditor. Fixed from the reviews: a hostile page could freeze the command, titles
  with words like `<think>` lost text, a paywall text passed as the whole article, and odd host names were accepted.
- **Real sites:** TechCrunch, OpenAI and Hugging Face were read from the development container (feeds and 8 articles). The
  trial showed menus and other stories in the text, so lines that are only links are now left out.
- **Deferred:** the other five sites, and a summary by the real model on Om's PC.
