# 001: Project scaffold and Claude Code setup

Status: done
Branch: main (initial commit)
Milestone: M0 (setup)

## Goal
Create the repo structure for local-harness before any harness code, following the Claude Code
Setup Playbook: a short CLAUDE.md, path-scoped rules, task skills, review subagents, hooks that
enforce the privacy rules, plus the Git, CI and docs setup from the planning workbook.

## Scope
- In: folder layout, pyproject (uv), pre-commit, CI, CLAUDE.md, `.claude/` (settings, rules, skills,
  agents, hooks), docs stubs, ADRs 0001-0004, ROADMAP, progress, CHANGELOG, bench script.
- Out: any harness code, GitHub remote, personal `~/.claude` setup.

## Acceptance
- [x] `uv sync` resolves with ADK pinned
- [x] ruff, mypy and pytest green
- [x] protect_paths hook blocks secrets/data/logs/.env and finished prompts (tested)

## Completion report
- **Changed:** whole scaffold, see the proposal doc
  (https://claude.ai/artifact/4PDUJHTrqqdhpyXy1QnkoG) and the initial commit.
- **Tested:** `uv lock`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`,
  `uv run pytest` (smoke + hook tests).
- **Deferred:** GitHub repo + branch protection; `uv run pre-commit install` on Om's machine;
  Notification hook toast not testable outside Windows; Codex AGENTS.md replaced by CLAUDE.md.
