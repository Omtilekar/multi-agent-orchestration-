---
name: new-adr
description: Write a new Architecture Decision Record in docs/decisions/. Use when a lasting design choice is made (framework, storage, model, boundary, dependency) or Om asks to record a decision.
argument-hint: "[short title]"
allowed-tools: Read Write Bash(git status *)
---

Record decision: $ARGUMENTS

Existing ADRs:
!`uv run --no-project python -c "import pathlib; print('\n'.join(sorted(p.name for p in pathlib.Path('docs/decisions').glob('*.md'))))"`

1. Take the next number (4 digits) and a kebab-case slug: `docs/decisions/NNNN-slug.md`.
2. Fill it from `docs/decisions/0000-template.md`. Keep it under 40 lines. Status starts as
   `Proposed` unless Om already decided, then `Accepted`.
3. If it replaces an older ADR, set the old one's status to `Superseded by NNNN`.
4. Add one line to the ADR list in `docs/architecture.md`.
