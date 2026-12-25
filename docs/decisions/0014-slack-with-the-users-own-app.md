# 0014. Slack through the user's own app, with a token that only reads

- Status: Accepted
- Date: 2026-12-25

## Context
The Slack agent has to read direct messages and the channels of the user, and never write. Slack offers a bot or a user token,
several ways to sign in, a search method and Slack's own MCP server. Slack gives apps that are offered to others
only one request per minute for reading messages. Internal apps are not affected.

## Decision
- The user makes an internal app in their own workspace, from a manifest in `docs/slack-setup.md`. It is not distributed.
- **User token, no bot.** A bot sees only channels that it was invited to, and none of the user's direct messages.
- **Nine scopes,** all `:read` or `:history`. Any other grant is refused and ended at once. The code can call five methods
  that read, and two to sign in and out.
- **PKCE** with a fixed loopback address, so that no client secret is needed. Slack wants the exact port in the app's settings.
  Token rotation is off: without it the token stays valid until the user ends it. If Slack still sends one that expires, the
  user has to sign in again.
- **No search at Slack.** `search.messages` is called a legacy method and shows only one of several matches that are close together.
  The connector reads the recent messages, and looks for the words on this PC. So Slack never receives what the user or the model looks for.
- In a chat, the email agent gets nothing of earlier Slack or chat answers: its search words go to Google.
- If Slack asks to slow down, what was read so far is used, and the rest counts as not read.
- **No MCP server of Slack.** It can also write.
- The model sees whole conversations, not single messages, because "yes, do that" means nothing alone.
- A message with a known order to an AI is withheld, and the rest of its conversation is shown.
- `harness.agents.slack` is a plain loop: agent, checks, at most two retries. It shares the critic with the email agent.
- `harness` without a question asks the email agent, and the Slack agent if Slack is connected. No model decides that.

## Consequences
- Each user has to make an app, and an administrator can refuse it.
- A search costs one request per channel, so at most 45 conversations are read. Large workspaces are read in part.
- Answers in threads that began before the searched days are missed.
- The daily briefing does not include Slack yet.
