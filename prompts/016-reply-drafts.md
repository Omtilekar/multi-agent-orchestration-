# 016: Draft an email reply to copy

Status: in progress
Branch: claude/project-thread-akdwa5
Milestone: none (asked for by Om, next to M1)

## Goal
`uv run harness --reply` drafts an answer to one email. Om picks the email, types a rough idea (or none), asks for changes, and
copies the text into Gmail. Gmail access stays read-only.

## Scope
- In: a list of recent emails from people, or a search by name or topic; a reply agent; changes to the draft; copying on Windows;
  the same as `/reply` in the chat.
- Out: saving a draft in Gmail (needs a wider scope), sending, replies in the dashboard, learning Om's writing style.

## Files
- New: `agents/reply.py`, `schemas/reply.py`, `clipboard.py`, tests
- Changed: `cli.py`, `agents/critic.py` (the check for orders to an AI now takes any emails), docs

## Acceptance
- [ ] A rough idea becomes a reply that keeps its meaning, tried with the real model on made-up mail
- [ ] Without an idea, the draft leaves gaps and decides nothing
- [ ] An email with known orders to an AI reaches no model
- [ ] Neither the idea nor the draft is stored or logged
- [ ] ruff, mypy, pytest green

## Completion report
