# 018: Slack agent, read-only

Status: in progress
Branch: claude/project-thread-5b59ls
Milestone: M8

## Goal
Om connects a Slack workspace once and can then ask about it: `uv run harness "Anything for me on Slack?"`. The harness can only
read. Messages go to the local model and nowhere else.

## Scope
- In:
  - Sign-in with the user's own Slack app, `--login`, `--logout` and `--check` for Slack, and a made-up workspace for `--fake`.
  - A Slack agent for direct messages, channels and threads, checked by code and the critic.
  - The planner and the chat know the Slack agent. New eval questions.
- Out:
  - Posting, reacting or changing anything. Files. More than one workspace.
  - Slack in the daily briefing, in the architecture picture of the dashboard, and as an MCP server.

## Files
- New: `src/harness/connectors/slack/`, `src/harness/connectors/credential_manager.py` (moved out of `connectors/gmail/credentials.py`),
  `src/harness/agents/slack.py`, `src/harness/schemas/slack.py`, `docs/slack-setup.md`, ADR 0014, tests
- Changed: planner, dispatch, chat, critic (`find_orders` for any agent), `cli.py`, chat table (new column), `evals/`, docs

## Acceptance
- [x] The app can only read: scopes, allowed methods, and any other grant is refused
- [x] No Slack text reaches the planner, the news agent, another agent in the same question, or a log
- [x] A message with orders to an AI is withheld, and no message can pose as the user
- [x] Everything else works without Slack
- [x] ruff, mypy, pytest green
- [x] Routing eval on Om's PC with `bonsai-2:9b`: at least 90%
- [ ] First run on Om's workspace

## Completion report
- **Changed:** the files listed above. No new packages. The Gmail sign-in code is unchanged, except that its Windows part and its loopback
  server can now be used by Slack too.
- **Tested:** ruff, mypy and pytest (fakes, a stub Ollama, a made-up Slack). On Om's PC with `bonsai-2:9b`, one run each: routing 37 of 40 and
  41 of 41 tuning questions, follow-ups in a chat 20 of 20, and whole questions with `--fake`. The first version of the planner got only 32
  of 40 (ADR 0009). Nothing has talked to the real Slack yet.
- **Reviewed:** code-reviewer and security-auditor. Fixed from the reviews: earlier Slack answers could end up in a Gmail search, a person
  named "You" could pose as the user, a doubt of the critic was dropped, a token that could not be saved stayed valid, a busy Slack lost
  everything read so far, and many direct messages pushed out all channels.
- **Open:** the first run on Om's workspace. Slack's documentation does not say clearly whether a sign-in through `localhost` gets a
  token that expires. If it does, the user has to sign in again, and a renewal has to be built.
