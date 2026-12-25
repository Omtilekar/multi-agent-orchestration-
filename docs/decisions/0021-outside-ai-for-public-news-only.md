# 0021. An outside AI for public news only

- Status: Accepted
- Date: 2026-12-25

## Context
Om wants to connect the AI of another company with an API key, kept simple and with seven providers, and asked for layers that keep the data safe
(task 025). A one-time code or a bank mail that reaches such a company is out of our hands: no check can take it back, and a check of the wording
misses some. ADR 0002 already allows a cloud model for public inputs, behind a setting.

## Decision
- **Private data never goes to an outside AI.** Om chose this over sending private data after a check or a click. Mail, messages, GitHub, calendar, chats
  and questions stay with the local model, and there is no setting to change that.
- **The boundary is in the code, not in a prompt or a filter.** One function sends text (`harness.agents.outside.OutsideNews.summarize`), and it takes
  only an `Article`, which only the news connector makes. Tests notice other code that asks the providers, makes an `Article`, or uses the network.
- **Only the summaries of news on the home page use it.** The commands, the chat, the briefing and the choice of headlines stay local.
- **Off until the user pastes a key,** which is kept in Windows Credential Manager. Without a key, or with one that cannot be read, nothing is sent.
- **Every send is recorded first** and shown on the page: which AI, which article, how much. What cannot be recorded is not sent.
- **The local AI steps in** if the outside one fails, and the page says so. A request is made once, because a second one could cost twice.
- **Claude, OpenAI, Gemini, Mistral, Grok, DeepSeek and OpenRouter,** each with one line on what it does with the text. DeepSeek does not promise not
  to train on it. It stays in the list because only public articles are sent, and its line says so.
- **Plain requests from the standard library.** Seven client libraries would be new packages, and each could send more than we see. The code reaches only the
  addresses in `providers.py`, and follows no redirects.

## Consequences
- The company learns which public articles the user opens, and the internet address and account of the user.
- The user pays for each summary.
- Models and terms change. `providers.py` has one or two models for each company, so a retired one needs an update of the app.
- Sending anything else would need a new decision by Om, a new ADR and changed tests.
