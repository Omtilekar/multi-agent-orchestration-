# Connectors

> Stub from task 001. Filled in from M1.

A **connector** owns auth and data access for one source and exposes **tools**: single, read-only,
typed capabilities (for example `search_emails`). Every tool returns a
Pydantic model. Agents receive tools through an explicit allow-list.

A mailbox implements `harness.connectors.gmail.Inbox`, which can only search. `EmailTools` turns it into the
agent's tool. Make a new one for each run. When a mailbox fails, only the class name of its exception reaches
the logs and the user, so raise a subclass of `InboxError` for each cause worth telling apart.

## Gmail
Setup for the user: [gmail-setup.md](gmail-setup.md). Why there is no client library: ADR 0006.

- `google.py` is the only module that talks to Google. It allows three addresses, follows no redirects and retries
  when Gmail is busy. Google's error messages are dropped, because they can quote the request.
- `auth.py` signs in and out. `credentials.py` keeps the refresh token in Windows Credential Manager.
- `real.py` searches the inbox only, not spam, trash or archived mail. It reads the 50 newest matches and reports the IDs
  of the others (at most 450). If there are more than 50, mail that Gmail sorted as promotions comes last. Each of the model's words is quoted, so it cannot act as a Gmail operator. Gmail
  matches whole words, while the made-up inbox also matches parts of words.
- For the search by meaning, `real.py` also lists all mail of the chosen time, archived and sent mail too, but no adverts, drafts, spam or trash (at most 20,000), and
  reads single mails by ID. Agents have no tool for that.
- `message.py` works out who is behind an email: `advertising` if Gmail put it in promotions, `bulk` if it has an
  unsubscribe header or comes from a social site, `automated` if it comes from a no-reply address, else `person`. Mail from a
  discussion list counts as `person`. It prefers the plain text of an email, else turns its HTML into text without hidden parts. Attachments
  are never read. An email that cannot be read is skipped and counted as not read. Long links are cut to their site, to save context.

## Sending replies
Setup for the user: [sending-setup.md](sending-setup.md). Why and when it may send: ADR 0029.

- `connectors/outbox/google.py` can send one message, and sign in and out. It never tries a message twice. Its errors say whether the reply was not sent, or that nobody can know.
- `compose.py` makes the `NewReply` from the email and the text: only the sender gets it. `message.py` of Gmail finds the address in the headers before decoding them.
- `real.py` sends it in the same conversation, as plain text. Gmail fills in who it is from.
- Only `api/home/desk.py` may call it, with what `core/approval.py` hands out after a yes.

## Slack
Setup for the user: [slack-setup.md](slack-setup.md). Why it is built this way: ADR 0014.

- `api.py` is the only module that talks to Slack. It allows five methods that read and two for signing in and out, follows no
  redirects, and waits as long as Slack asks if that is at most a minute. Slack's texts in errors are dropped, only its short codes stay.
- `auth.py` signs in and out with PKCE, without a client secret. The token is in Windows Credential Manager.
- `real.py` reads the newest 200 messages of at most 45 conversations, direct messages first but channels too, and at most 40 threads with new
  answers. It turns Slack's codes for people, channels and links into plain names. Files are only mentioned.
- For the search by meaning, `real.py` also reads one day of one conversation (`part`).
- `tools.py` looks for the words on this PC and shows the model at most 10 messages per conversation. What concerns the user
  gets the text budget first: direct messages, and conversations that mention the user.

## AI news
`harness.connectors.news` is a local MCP server and its client (ADR 0007).

- `sources.py` lists the sites: TechCrunch, The Verge, Ars Technica, The Decoder, MIT Technology Review, OpenAI, Google
  DeepMind and Hugging Face. To add one, add its feed and its host names there.
- `web.py` is the only module that talks to them: https GET to the listed hosts, also after a redirect.
- `page.py` turns feeds and pages into text. `reader.py` picks at most 15 headlines of the last 7 days, 3 per site.
- `server.py` serves `list_headlines` and `read_article`. `client.py` starts it as a process and writes the audit log.
- If a page cannot be read, the text is the description from the feed. A summary of a short text says that it may miss
  most of the article.

## GitHub
Setup for the user: [github-setup.md](github-setup.md). Why no agent takes part: ADR 0013.

- `api.py` is the only module that talks to GitHub: GET requests to `api.github.com`, without redirects.
- `auth.py` keeps the token in Windows Credential Manager. It accepts only fine-grained tokens, because the older kind
  cannot be limited to reading. It cannot see which permissions a token has.
- `real.py` reads one update: review requests, assigned threads, what changed in the user's own repositories and in threads
  that the user takes part in, and failed GitHub Actions of the 20 last used repositories. A part that fails is named in the update.
- GitHub's notification list is not used, because it works only with the older kind of token. So releases, and commits
  without a pull request, do not show.

## Google Calendar
Setup for the user: [calendar-setup.md](calendar-setup.md). Why it may add events: ADR 0019.

- `google.py` is the only module that talks to the calendar. It allows listing events, looking at one, and adding one without telling any guest. Changing
  and deleting are refused, although the permission covers them.
- `auth.py` signs in with the flow and the Google client of Gmail, but as a sign-in of its own. Google ends all permissions of an app together, so
  signing out of Gmail or the calendar tells Google only if the other is not connected.
- `real.py` reads the main calendar only. Declined events, birthdays and work places are left out. A new event gets an ID made from the email and the time, so
  that a second click, or a second try after a lost answer, adds nothing twice.

| Connector | Status | Tools | Scope |
| --- | --- | --- | --- |
| Gmail | real mail (M1), and a made-up inbox for tests and `--fake` | `search_emails` | `gmail.readonly` |
| AI news | public websites, and made-up news for tests and `--fake` | `list_headlines`, `read_article` | none |
| Slack | real workspace, and a made-up one for tests and `--fake` | `search_slack` | nine user scopes that read |
| Calendar | real Google calendar, and a made-up one for tests and `--fake` | none for agents; code calls `read_calendar`, and `add_event` after a click | `calendar.events.owned` |
| GitHub | real account, and made-up news for tests and `--fake` | none for agents; code calls `read_updates` | fine-grained token: Actions, Issues, Pull requests, all read-only |

MCP: the news connector is an MCP server already. From M6, the others are also served as local MCP servers and consumed with
`McpToolset(tool_filter=[...])`.
