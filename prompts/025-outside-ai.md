# 025: An outside AI for the news, with guardrails

Status: done
Branch: claude/project-thread-kr5d96
Milestone: asked for by Om, outside the roadmap

## Goal
The user can choose one of seven companies on the Profile page and paste an API key. Its AI then sums up news articles, and nothing private can reach it.

## Scope
- In: `harness.connectors.outside_ai`, the gate `harness.agents.outside`, its page in Profile, the record of what was sent.
- Out: private data (Om's choice, ADR 0021), the commands and the chat, choosing a model, a spending limit in the app.

## Acceptance
- [x] Off until a key is connected, and off at once when it is turned off
- [x] Only a public article can be sent, and tests guard that
- [x] The key is only in Windows Credential Manager, and in no log or page
- [x] ruff, mypy, pytest green
- [ ] Tried with a real key

## Completion report
- **Changed:** `connectors/outside_ai/`, `agents/outside.py`, `api/home/`, `schemas/outside.py`, `storage/outside.py`, one new table, `cli.py`. No new packages.
- **Tested:** ruff, mypy and pytest on Linux, over HTTP with made-up data and a pretend provider, and by hand in Chromium.
- **Reviews:** code and security. No way was found by which private data reaches a provider. Fixed: a key pasted for the wrong company was sent there more easily
  than needed, "off" was shown while a key could not be read, a failed record left the user without a summary, and the tests of the boundary missed some imports.
- **Not tried:** a real key at any of the seven, and Om's PC. Names of models and addresses come from the documents of the companies, except the address of Grok's API.
