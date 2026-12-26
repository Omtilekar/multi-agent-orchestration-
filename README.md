# local-harness

A local multi-agent assistant for Windows. Each morning it reads your inbox (and Slack on request,
Calendar and GitHub), and a team of local AI agents writes you a one-page briefing. You can also
chat with it about your own data.

**Privacy model:** the models run on your machine through [Ollama](https://ollama.com). Email and
other personal content never go to a cloud model. If you connect the AI of another company yourself, it
gets only public news articles ([guide](docs/outside-ai.md)). The agents only read: none of them can send, delete or post
anything. Only you can send a reply, after you have seen exactly what goes to whom ([guide](docs/sending-setup.md)), or add a meeting to your own Google calendar.

> Status: pre-alpha, milestone M1. See [ROADMAP.md](ROADMAP.md) and [progress.md](progress.md).

![The overview page of the dashboard, with the architecture](docs/images/dashboard.png)

## How it works

A **planner** agent splits a request across read-only **specialist** agents, a **critic** checks
their results (including for prompt injection hidden in emails), and a **synthesizer** writes the
answer. Agents are built with [Google ADK](https://adk.dev); all model calls queue through one GPU
lock so an 8 GB GPU is enough. Details: [docs/architecture.md](docs/architecture.md).

## Requirements

- Windows 10/11, an NVIDIA GPU with 8 GB VRAM (or CPU, slowly)
- [uv](https://docs.astral.sh/uv/) and Python 3.12 (`uv python install 3.12`)
- [Ollama](https://ollama.com) running locally

## Install (no terminal)

Open `My-day-setup.exe` and follow [docs/install.md](docs/install.md). It puts the home page on your desktop as an icon, and the page installs the AI and connects
your accounts.

## Quick start (development)

```powershell
git clone <repo-url> local-harness
cd local-harness
uv sync
uv run pre-commit install
copy .env.example .env
uv run pytest
uv run harness --fake "What needs my attention?"
uv run harness --fake --briefing
uv run harness --fake "What does the school want, and is there news about Quillmind?"  # two agents
```

The last two commands need Ollama and the model in `.env`. They use a made-up inbox, so no real email is read.
`--briefing` writes the daily briefing as Markdown. To use your own Gmail, read-only, follow [docs/gmail-setup.md](docs/gmail-setup.md).

To ask several questions, run `uv run harness --chat` (`--fake` for the made-up inbox). It understands follow-ups and remembers
earlier chats for 30 days. For the memory, run `ollama pull nomic-embed-text` once.

To ask your own mail, Slack and notes by meaning, switch on the Search page of `uv run harness --home`, or try `uv run harness --fake --search "Who needs my signature?"`.
The index holds no text and stays on the PC.

To ask aloud and hear the answer, switch on the Talk page of `uv run harness --home`. It listens only after a click, and no sound is saved or leaves the PC
([how well it works](docs/voice.md)).

To answer an email, run `uv run harness --reply`, or `--reply Sofia` to find one by name or topic. Pick the email, type roughly what you want
to say, ask for changes, and copy the draft into Gmail. This command cannot send it: the home page can, after your yes.

For AI news, run `uv run harness --news` and type the number of a headline to get a summary (`--fake` for made-up news).

For a GitHub update every morning, follow [docs/github-setup.md](docs/github-setup.md). To see what it looks like, run
`uv run harness --fake --github-page`.

For your day on one page, run `uv run harness --home`: cards for mail, AI news, GitHub, Slack and your calendar. Click a mail for a summary and a
reply draft to copy, or to send once you have checked it. It works on this PC only and closes with Ctrl+C. With `--fake`, everything in it is made up.
It starts in a simple mode. The technical mode, on its Profile page, also shows what each agent does and has options for the AI.

To see past runs, the audit log and what the critic flagged, run `uv run harness --dashboard`. It opens in your browser, works on this
PC only, and closes with Ctrl+C. To show the project to others, use `uv run harness --dashboard --fake`: all runs in it are made up,
and it needs no model.

Developer guide: [docs/development.md](docs/development.md). Security model:
[docs/security.md](docs/security.md).
