# local-harness

**A team of AI agents that sorts my mail, drafts replies and sums up my day, on one 8 GB graphics card. No cloud model ever sees a private message.**

A planner splits each question between specialist agents, a critic checks what they say about mail and Slack, and code, not a model, decides what an
agent may do. It runs on Windows with [Google ADK](https://adk.dev), [Ollama](https://ollama.com), MCP and SQLite.

![The home page: mail sorted by importance, AI news, GitHub, Slack and calendar](docs/images/home.png)

<sub>All mail, messages and news in the pictures are made up. The model that sorted them is the real one.</sub>

## What it does
- **Sorts mail by importance** and says why. A mail opens with a summary, and a rough idea such as "yes, thursday" becomes a full reply to copy.
- **Answers questions** that need several agents, such as "Which emails need an answer from me, and is there AI news about a new model?", and names its sources.
- **Remembers** what you tell it ("I left the pilot project") and learns from your corrections, without training the model.
- **Filters out orders to an AI** that somebody hides in a mail, a Slack message or a news article. Most made-up attacks are caught, [but not all](docs/results.md).
- **Shows its work:** every run, model call, tool call and critic flag can be looked up in the browser.

## Architecture

```mermaid
flowchart LR
    you([You]) --> planner

    subgraph pc["This PC"]
        planner["<b>Planner</b><br/>splits the question"]
        subgraph team["Specialists, kept apart from each other"]
            email["<b>Email agent</b>"]
            slack["<b>Slack agent</b>"]
            news["<b>News agent</b>"]
            chat["<b>Chat agent</b><br/>earlier chats"]
        end
        guard{{"<b>Injection filter</b><br/>code, no model"}}
        critic["<b>Critic</b><br/>checks each draft"]
        answer["<b>Answer</b> or<br/>daily briefing"]
        planner --> email & slack & news & chat
        guard --> email & slack & news
        email & slack --> critic
        critic -. "sends back,<br/>at most twice" .-> email
        critic --> answer
        news & chat --> answer
        llm[("<b>One local model</b><br/>Ollama, Bonsai 9B<br/>one call at a time")]
        db[("<b>SQLite</b><br/>tasks, audit log,<br/>chats, notes")]
        team ~~~ llm
        critic ~~~ db
    end

    subgraph net["Internet, read-only"]
        gmail["Gmail"]
        slackapi["Slack"]
        sites["8 AI news sites<br/>through a local MCP server"]
    end
    gmail & slackapi & sites --> guard
```

All agents share the one model and the one database. The home page adds agents for single jobs, such as summaries, replies, meetings and notes. They have no tools at all.
More in [docs/architecture.md](docs/architecture.md), and the reasons in [decision records](docs/decisions/).

## What is worth a look
| Topic | How it is done here | Code |
| --- | --- | --- |
| **Multi-agent orchestration** | The planner returns a typed plan and code runs it, so mail never reaches the agent that talks to news sites | [planner](src/harness/agents/planner.py), [dispatch](src/harness/agents/dispatch.py), [ADR 0009](docs/decisions/0009-planner-returns-a-plan.md) |
| **Local inference** | One model for all agents, a lock that lets one call through at a time, and a text budget, because Ollama silently cuts prompts that are too long | [llm](src/harness/llm/), [ADR 0005](docs/decisions/0005-bonsai-default-local-model.md) |
| **Critic loop** | Code checks facts and numbers, a second agent looks for manipulation, and a bad draft goes back with the reasons | [critic](src/harness/agents/critic.py), [ADR 0008](docs/decisions/0008-critic-and-orders-to-an-ai.md) |
| **Guardrails** | A fixed list of read-only tools for each agent, limits on calls and time, and a filter for disguised orders | [rights](src/harness/core/rights.py), [injection](src/harness/core/injection.py), [ADR 0024](docs/decisions/0024-guardrails-in-code.md) |
| **Memory** | Earlier chats are found by meaning. Lasting notes are saved only by the user, and reach only agents without tools | [memory](src/harness/memory/), [ADR 0023](docs/decisions/0023-notes-that-only-the-user-saves.md) |
| **MCP** | The news sites sit behind a separate server process that gets no settings and no personal data | [news](src/harness/connectors/news/), [ADR 0007](docs/decisions/0007-ai-news-through-local-mcp-server.md) |
| **Structured output** | Every model answer is checked against a Pydantic schema. Dates, senders and sources are filled in by code | [schemas](src/harness/schemas/) |

## Measured, not guessed
With the real 9B model on an RTX 5060 laptop graphics card (8 GB), and only on made-up data:

- **37 of 40** questions went to the right agents.
- **22 of 24** mails that a saved note should change were sorted right, and 12 of 24 without the notes.
- **93 tokens per second** with 3.8 GB of graphics memory. The usual 4-bit version of the same model gives about as many right answers, but writes 49 per second and needs 6.2 GB.

The sets are small and made by the same people as the prompts, so read them as regression tests and not as a benchmark. All results, with what went wrong:
[agent tests](docs/results.md) and [local model comparison](docs/local-inference.md).

## Try it
You need [uv](https://docs.astral.sh/uv/). This one needs no model and no account, and shows made-up runs in the browser:

```powershell
git clone https://github.com/Omtilekar/multi-agent-orchestration-.git local-harness
cd local-harness
uv sync
uv run harness --dashboard --fake
```

![The overview page of the dashboard, with a picture of how the agents work together](docs/images/dashboard.png)

With [Ollama](https://ollama.com) and `ollama pull bonsai-2:9b`, the agents work on a made-up inbox:

```powershell
copy .env.example .env
uv run harness --home --fake
uv run harness --fake "Which emails need an answer from me, and is there AI news about a new model?"
```

| Command | What it does |
| --- | --- |
| `harness --home` | The day on one page. Its technical mode shows what each agent does |
| `harness "<question>"`, `harness --chat` | One question, or a chat that remembers earlier ones (`ollama pull nomic-embed-text` first) |
| `harness --briefing` | The daily briefing as Markdown |
| `harness --reply sofia` | Drafts a reply from a rough idea, to copy |
| `harness --news`, `harness --github` | AI headlines with summaries, and what is new on GitHub |
| `harness --dashboard` | Past runs, the audit log and what the critic flagged |

Put `uv run` in front, and add `--fake` for made-up data. To use your own accounts: [Gmail](docs/gmail-setup.md), [Slack](docs/slack-setup.md),
[Google Calendar](docs/calendar-setup.md), [GitHub](docs/github-setup.md). There is also a [setup file for Windows](docs/install.md) that needs no terminal.

## Privacy
- Mail, messages, calendar and memory are read only by the model on this PC. There is no fallback to a cloud model.
- The app cannot send, delete or post anything. The one thing it can write is a meeting that you add to your own calendar with a click.
- If you connect the AI of another company yourself, it gets [public news articles only](docs/outside-ai.md).

What can still go wrong, and what is done about it, is in the [security model](docs/security.md).

## Where it stands
Pre-alpha, and built for one user. The agents were tested with the real model on made-up mail, and only a little on a real inbox. The summary of an email can still miss
a detail or pass on a false claim. What works and what does not is in [progress.md](progress.md), and what comes next in [ROADMAP.md](ROADMAP.md).

It is checked with strict typing (mypy), ruff and more than 1,300 tests on Windows and Linux. It was built with Claude Code: each task has a
[written brief and report](prompts/). How to work on it: [docs/development.md](docs/development.md).
