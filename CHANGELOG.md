# Changelog

All notable changes are recorded here. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Fixed
- A setting could fail to save while the agents were busy writing their records: writers now take turns (task 024).
- An answer about email no longer fails when the model names the kind of sender as its category (task 014).

### Added
- Send a reply from the home page: the app shows who gets it and every word of it, and sends it only after your yes. Sending has a sign-in of its own that cannot read mail, and no agent
  can use it (task 040, ADR 0029).
- Voice: ask a question or for your briefing aloud, and hear the answer. A Talk page, off until you switch it on, and `harness --voice`. Speech runs on the PC, and no
  sound is saved (task 039).
- `HARNESS_SMALL_MODEL` lets a small model do the easy work, with the main model as fallback. It is off, because it did not make the app faster on a card with 8 GB:
  `docs/model-choice.md` has the measurements (task 038).
- Step-by-step traces: the page of a run shows every step of each agent with its time and tokens, where the time went, and the sums of each agent. A trace can be saved
  as an OpenTelemetry file. It holds no text, and nothing is sent anywhere (task 037).
- Search by meaning: ask your own mail, Slack and notes a question in your own words, and get an answer with its sources. A Search page, off until you switch it
  on, and `harness --search`. It keeps no text, only numbers that stand for it, and only on the PC (task 036).
- docs/results.md: one page with all test results of the agents, good and weak, how to repeat them and how far to trust them (task 030).
- A memory for the agents: write down who somebody is, what matters to you or how replies should sound, in an open mail, on the new Memory page or in the chat with
  "Remember that ...". The AI can suggest a note, and only you save it. Notes can be changed, deleted, limited in time and switched off (task 027).
- Stronger guardrails: disguised and hidden orders to an AI are found in mail, Slack and news, each agent has fixed rights and limits, and links are left out of what
  the AI writes. Profile has a Protection card, and the technical mode a page that says what was stopped and why (task 028).
- The home page learns from you: mark a mail as important or not, rate its summary, or change a reply draft before you copy it. The next mails are sorted, summed
  up and answered with that in mind. All of it stays on the PC, and Profile can switch it off or forget it (task 026).
- Outside AI on the Profile page: connect Claude, OpenAI, Gemini, Mistral, Grok, DeepSeek or OpenRouter with an API key to sum up AI news. Only public articles
  are sent, never mail, messages or anything else private. Guide: docs/outside-ai.md (task 025).
- The home page has a simple and a technical mode. The technical one adds an Agents tab (what each agent does, runs, tasks, audit log, critic flags) and
  options for the AI. The simple one, which it starts in, explains problems without technical words (task 024).
- Google Calendar on the home page: the next 30 days, and meetings that people suggest in a mail. One click adds such a meeting to the calendar, with a
  reminder 10 minutes before. `harness --login calendar`, or Profile on the page. Setup: docs/calendar-setup.md (task 023).
- A checkbox on every mail of the home page to mark it as read, which highlights it, and a star on every important mail.
- Profile page: people who are always important, Windows pop-ups for important mail and Slack messages with quiet hours, dark colors, the
  tone of reply drafts, the order of the cards, and deleting what is saved (task 021).
- `My-day-setup.exe`: installs the home page on Windows without a terminal, with a desktop icon and the choice to open it when Windows starts. The page
  can install Ollama and the model, and has a Quit button. It suggests a model that fits the PC (task 022).
- The home page updates itself every hour, each tab has its own refresh button, and a Profile page has settings and connects Gmail, Slack
  and GitHub without the terminal (task 020).
- `harness --home`: one page in the browser with cards for mail, AI news, GitHub and Slack. Important mail is marked, a mail opens with
  a summary, and a reply can be drafted, changed and copied there (task 019).
- `harness --reply`, and `/reply` in the chat: drafts an answer to an email from a rough idea, to copy into Gmail. Nothing is sent
  or saved (task 016).
- Slack, read-only: `harness --login slack`, a Slack agent that answers questions about direct messages, channels and threads,
  and the critic checking it. `harness` without a question asks it too once Slack is connected. Setup: docs/slack-setup.md (task 018).
- `harness --github`: what is new on GitHub and what waits for you, read-only and without a model. `--github-daily 07:00`
  opens it as a page every morning, `--github-login` connects the account (task 017).
- `harness --dashboard --fake`: the dashboard with made-up runs only, to show to others. It can play a sample run (task 015).
- An overview page: architecture, last seven days, safety, results and roadmap (task 015).
- `harness --chat`: follow-up questions, and a memory of earlier chats that survives a restart. `/forget` deletes it (task 014).
- `harness --dashboard`: runs, tasks, audit log and critic flags in the browser, with search. For this PC only (task 013).
- What the critic flags is kept in the database, without email text (task 013).
- Planner: a typed question goes to the email agent, the news agent, both, or nobody. The news agent can now answer a
  question from this week's AI headlines. `evals/routing.py` measures the routing (task 012).
- Critic: checks each answer with code, sends it back at most twice, and warns about what is left. Emails with known
  orders to an AI are withheld from the model, and a critic agent looks for others (task 010).
- `harness --briefing` writes the daily briefing as Markdown and saves one per day (task 009).
- `harness --news`: AI headlines from eight sites, and a summary by the local model of the one you pick. The news comes
  from a local MCP server (task 011).
- `harness --check` tests the Gmail connection and prints only counts and error codes (task 007).
- Real Gmail, read-only: `harness --login`, `harness --logout`, and answers from the user's own inbox. The sign-in is
  kept in Windows Credential Manager (task 007).
- Old records are deleted at every start: model calls, tool calls and tasks older than
  `HARNESS_RETENTION_DAYS`, 30 by default (task 006).
- `uv run harness "<question>"`: the first agent answers questions about a made-up inbox through local Ollama,
  and records the run in the database (task 005).
- SQLite database with an audit log of every model and tool call, and a task board (task 004).
- `harness.env.load_env()` reads settings from `.env`, so `HARNESS_MODEL` no longer has to be set in
  each shell (task 003).
- `HARNESS_THINK` setting for model thinking, off by default. Before, Ollama let the model think on
  every call.
- `bench/bench_email.py`: 11 harder, made-up email tasks with automatic scoring.
- GPU-locked model client `harness.llm.LocalLlm`: local Ollama only, one call at a time, one metadata-only
  record per call, provider error text kept out of logs (task 002).
- Project scaffold: uv project, package layout under `src/harness/`, pre-commit (gitleaks, ruff, mypy),
  GitHub Actions CI, docs and ADRs 0001-0004 (task 001).
- Claude Code setup: CLAUDE.md, path-scoped rules, `/start-task`, `/finish-task`, `/plan-feature`,
  `/new-adr`, `/new-agent` skills, code-reviewer, test-runner and security-auditor subagents,
  hooks that protect personal data and format Python (task 001).

### Changed
- New design for the dashboard, with a time line of each run (task 015).
- Everything with `--fake` is kept in `demo.db`, apart from the real records (task 015).
- `--fake` can be combined with `--briefing` (task 009).
- Gmail searches read up to 50 emails, and adverts no longer push other mail out (task 008).
- `harness` reads real Gmail by default. The made-up inbox needs `--fake` (task 007).
- `search_emails` waits for the mailbox in a worker thread (task 007).
- The default context is 8192 tokens, which still fits on the GPU with Bonsai (ADR 0005, task 005).
- Task goals are limited to 1000 characters (task 005).
- `LocalLlm` requires a recorder, and `LogRecorder` is gone: calls go to the audit log (task 004).
- `bonsai-2:9b` is the documented default model (ADR 0005).
- Ollama is reached at `127.0.0.1` by default. On Windows, `localhost` added about 0.25 s per call.

### Fixed
- What is due today or tomorrow is always `urgent`, and an answer no longer denies an email that was withheld (tasks 008, 010).
- Adverts and other bulk mail are no longer marked `urgent` or `reply`, deadlines must be in the email, and confidence
  is no longer `high` when mail was left out (task 008).
- A Gmail search without matches no longer fails if Google sends an empty answer (task 007).
- Email text can no longer reach the logs through the error message of a tool, or through a tool name the
  model made up (task 006).
- Nested types in tool parameters reach the model. Ollama dropped them (task 005).
- The first model call on a fresh Windows install no longer downloads a tokenizer file, so it works
  offline (task 002).
