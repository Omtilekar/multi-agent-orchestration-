# 016: Draft an email reply to copy

Status: done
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
- [ ] A rough idea becomes a reply that keeps its meaning, tried with the real model on made-up mail (mostly, see below)
- [x] Without an idea, the draft leaves gaps and decides nothing
- [x] An email with known orders to an AI reaches no model
- [x] Neither the idea nor the draft is stored or logged
- [x] ruff, mypy, pytest green

## Completion report
- **Changed:** the files listed above. No new packages, no change to the database or to the Gmail permission.
- **Tested:** ruff, mypy and pytest (fakes and a stub Ollama). Six rounds with `bonsai-2:9b` on Om's PC with made-up mail; the last one had
  29 of 32 right (`tests/integration/test_reply_ollama.py`).
- **Reviewed:** code-reviewer and security-auditor after the first version, no critical findings, warnings fixed. The way the draft is
  written was changed after that.
- **Changed on the way:** the model wrote the whole reply at first, and promised things that Om had not said. Now each sentence must belong
  to words that Om typed.
- **Not solved:** the model can still mix up who does what ("photos tonight" became "send me the photos") or who is meant ("legal" became
  "you"). Only "he", "she" and "they" are checked. So the harness always says to read the draft first.
- **Not tried:** real mail, and copying to the clipboard on Om's PC (a test does it on Windows in CI).
