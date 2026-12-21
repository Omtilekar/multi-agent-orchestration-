---
name: finish-task
description: Close the current numbered task. Runs all checks, writes the completion report into the task prompt, updates progress.md and CHANGELOG.md, and makes one Conventional Commit. Use when Om says the task is done or to wrap it up.
disable-model-invocation: true
allowed-tools: Read Edit Write Bash(uv run *) Bash(git status *) Bash(git diff *) Bash(git log *) Bash(git add *) Bash(git commit *)
---

Finish the current task.

Branch and changes:
!`git status --short --branch`
!`git diff --stat main...HEAD`

1. Find the task prompt from the branch name (`task/NNN-slug` -> `prompts/NNN-slug.md`).
2. Run `uv run ruff check --fix .`, `uv run ruff format .`, `uv run mypy`, `uv run pytest`.
   If anything fails, fix it and rerun only what failed. Do not continue while red.
3. Use the `code-reviewer` subagent on the diff. If the diff touches `connectors/`, `llm/`, logging
   or prompts sent to models, also use the `security-auditor` subagent. Fix Critical findings.
4. Fill the prompt's **Completion report**: what changed (files), what was tested (commands + counts),
   what was deferred and why. Tick the acceptance boxes that are met. Set `Status: done` on the
   last edit (the prompt becomes immutable after this).
5. Update `progress.md` (current state only; move anything older than the last 3 tasks to
   `docs/history/`) and add an entry under `## [Unreleased]` in `CHANGELOG.md`.
6. Commit everything in one Conventional Commit: `<type>(<scope>): <summary> (task NNN)`.
7. Report to Om in 5 lines or fewer and suggest `git push -u origin HEAD` plus opening a PR.
   Do not push yourself.
