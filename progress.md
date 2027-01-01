# Progress

Current state only. Older entries move to [docs/history/](docs/history/).

**Milestone:** M1 in progress
**Last task:** 015 dashboard redesign (M5), 016 reply drafts, 017 GitHub update, 018 Slack (M8), 019 home page, 020 refresh and Profile page, 021 important people and pop-ups, 022 setup file for Windows, 023 Google Calendar, 024 simple and technical modes, 025 outside AI, 026 learning from corrections, 027 memory, 028 guardrails, 030 results page, 036 search by meaning, 037 step-by-step tracing, 038 smart model choice, 039 voice, 040 actions with approval
**Next task:** not chosen yet (M6 and M7 are next on the roadmap)

## State
- Repo scaffold, Claude Code setup (CLAUDE.md, rules, skills, subagents, hooks), CI and docs in place.
- `harness.llm.LocalLlm` is the model class for all agents: local Ollama only, one call at a time, one
  `ModelCallRecord` per call.
- `harness.storage` holds the SQLite database (`harness.db` in the data folder). Model calls are recorded
  by `AuditRepository`, tool calls by the ADK plugin `harness.core.audit.AuditPlugin`, and tasks by
  `harness.core.task_board.TaskBoard`.
- Default local model: `ollama_chat/bonsai-2:9b` (ADR 0005), set through `HARNESS_MODEL`.
  Thinking is off unless `HARNESS_THINK=true`.
- Rows older than `HARNESS_RETENTION_DAYS` (default 30) are deleted at each start (`harness.core.retention`).
- `uv run harness "<question>"` (`harness.cli`) asks the planner first (ADR 0009). It picks the email agent with the critic, the news agent,
  the Slack agent, several or nobody. `harness.agents.dispatch` runs the plan. `evals/routing.py`: 37 of 40 right with Bonsai (target 36).
  `uv run harness --briefing` adds the synthesizer, prints a Markdown briefing and saves one per day.
  `--fake` uses the made-up inbox in `tests/fixtures/emails/`. The graphs are in `harness.agents.flow`.
- `uv run harness --news` (task 011) lists AI headlines from the MCP server `harness.connectors.news.server`, and
  `harness.agents.news` summarizes the one the user picks. Tried on three of the
  eight real sites, not yet with the real model.
- `uv run harness --dashboard` shows the project and past runs in the browser (`harness.api.dashboard`, ADR 0010). With `--fake`
  it shows made-up runs only, for Om's resume and LinkedIn. Tried with made-up data on Linux, not yet on Om's PC.
- `uv run harness --login slack` connects Slack, read-only (`docs/slack-setup.md`, ADR 0014). `harness.agents.slack` answers questions about it,
  also in a chat. Tried with made-up messages only: not yet on Om's workspace.
- `uv run harness --github` shows GitHub news without a model, and `--github-daily 07:00` opens it as a page every morning (task 017,
  ADR 0013, `docs/github-setup.md`). Not yet tried with Om's own token.
- `uv run harness --home` shows mail, AI news, GitHub and Slack as cards in the browser (task 019, `harness.api.home`, ADR 0015), with
  summaries and reply drafts to copy. Tried with made-up data and a stub model on Linux: not yet with Bonsai or on Om's PC.
- The home page updates itself every hour, and its Profile page has settings and connects Gmail, Slack and GitHub (task 020, ADR 0016). Tried with
  made-up accounts only: no real sign-in through the page yet.
- The Profile page also has important people, pop-ups with quiet hours, dark colors, tone of replies, order of the cards, and deleting records
  (task 021, ADR 0017). No pop-up has been seen on a real screen yet, and the tones have not been tried with Bonsai.
- The home page shows Google Calendar, and offers to add meetings found in mail with a reminder 10 minutes before (task 023, ADR 0019, `docs/calendar-setup.md`).
  `tests/integration/test_meetings_ollama.py` with Bonsai: 16 of 16 made-up mails right. Not yet tried with a real calendar.
- The home page starts in a simple mode. The technical mode, switched on in Profile, adds an Agents tab and options for the AI (task 024, ADR 0020). Tried with
  made-up data and a stub model: the options have not been tried with Bonsai.
- The Profile page can connect the AI of another company with an API key, for the summaries of public news only (task 025, ADR 0021, `docs/outside-ai.md`).
  Tried with made-up data only: no provider has been asked with a real key.
- Guardrails that do not depend on the model (task 028, ADR 0024): `core/rights.py`, `core/guard.py`, `core/answers.py`, more disguises in `core/injection.py`, and the page
  Protection. `evals/attacks.py` with Bonsai: 1, 2 and 2 of 36 new attacks got
  through unnoticed in three runs (target: at most 1). 3 of 33 harmless mails were doubted.
- The home page learns from corrections: marked mails, rated summaries and copied replies (task 026, ADR 0022, `harness.agents.lessons`). The model itself is
  not changed. `evals/feedback.py` with Bonsai: 12 of 12 mails like marked ones right (5 without marks),
  33 to 34 of 36 others (34 to 35 without). Not yet tried with real mail. A practice training of the model worked on Om's PC; Om decides about training at night.
- The agents remember notes that the user saves (task 027, `harness.memory.notes`, ADR 0023): Memory page, a field in each open mail, and "Remember that ..." in the chat.
  `evals/memory.py` with Bonsai: 22 of 24 mails that a note should change right (12 without notes), 30 of 33 others (28 without). Not yet tried with real mail.
- Search by meaning over mail, Slack and notes (task 036, ADR 0025): a Search page, off until the user switches it on, and `harness --search`. The index holds no text. `evals/search.py` with
  Bonsai: right text in the first three for 22 of 24 questions (14 by equal words), 27 of 30 answers right. Not yet tried with real mail.
- `packaging/windows` builds `My-day-setup.exe` in CI (task 022, ADR 0018, `docs/install.md`): desktop icon, start with Windows, and a page that installs Ollama and the
  model. Tested in CI with made-up data. Not yet on a PC of a person, and not yet with a real installation of Ollama.
- `docs/results.md` has all test results of the agents with Bonsai, the version that they belong to, and what they do not show (task 030). Measured three times on `main`
  with all parts merged.
- Everything with `--fake` is stored in `demo.db`, never in `harness.db`.
- `uv run harness --chat` answers follow-ups and remembers earlier chats (`harness.memory`, `harness.agents.chat`, ADR 0011).
  `evals/chat.py` with Bonsai: 20 of 20 follow-ups routed right, 11 of 12 questions about email passed on, 13 of 14
  older chats found. Not yet tried with real mail.
- `uv run harness --reply` (or `/reply` in the chat) drafts an answer to one email from a rough idea, for Om to copy
  (`harness.agents.reply`). Not yet tried with real mail.
- `harness --login` signs in to one Gmail account, read-only (`docs/gmail-setup.md`, ADR 0006).
- `harness.env.load_env()` reads `.env`; the shell wins. Each entry point must call it first.
- Step-by-step traces (task 037, ADR 0026): `harness.core.tracing` records each step of a run as an OpenTelemetry span, and the page of a run (dashboard and Agents tab) shows time and
  tokens of each, with a file to save. No text in it, nothing is sent. Tried with stub models and made-up runs only: not yet with Bonsai or in a viewer such as Jaeger.
- A small model for easy work (task 038, ADR 0027, `docs/model-choice.md`): built, but off, because on Om's PC it saved less than a second per question and cost seconds after a
  pause. `HARNESS_SMALL_MODEL` switches it on.
- The home page can send a reply after a yes to exactly what it shows (task 040, ADR 0029, `docs/sending-setup.md`): `core/approval.py`, `connectors/outbox`, a sign-in of its own with
  `gmail.send`. Om chose email replies only: no Slack messages, no tidying of Gmail. Tried with made-up mail and a made-up Google only: no real mail was ever sent.
- Voice (task 039, ADR 0028, `docs/voice.md`): a Talk page, off until the user switches it on, and `harness --voice`. Speech runs on the processor. `evals/voice.py` with Bonsai on Om's PC, with a synthetic
  voice: 6 of 6 made-up questions understood and answered, 7 to 26 s until the answer starts, of which 3 to 4 s are speech. Not yet tried with a real microphone or a real voice.

## Known gaps
- A reply goes to the sender only: no reply to all, no attachments, and the earlier mail is not quoted. After a restart, the page does not know that a mail was answered.
- The voice knows English only and no follow-ups. It may write a name in another way ("Sophia"), and then a search can miss the mail. The page lets the user correct it.
- Nothing is said while the agents work, up to 24 s for a briefing.
- Bonsai picks the wrong headlines for 6 of 16 made-up questions, and all of them if none fits. Qwen3.5 4B got 15 right.
- The search repeats a false payment claim of a mail as a fact. Code adds a note, but the critic misses some.
- The search does not know the calendar, GitHub or attachments, and the chat does not use it yet. How long a year of real mail takes to index is not measured.
- A note on something that the user has given up can take a mail on a similar topic off the important ones. It stays in the list.
- Notes do not reach the search of the chat ("did my landlord write?"), the briefing or `--reply`.
- The setup file is not signed, so Windows warns about it, and there is no public place to download it.
- An installed app does not update itself.
- The home page suggests smaller models for weaker PCs, but only `bonsai-2:9b` was measured with our prompts.
- A reply draft can mix up who does what, or who is meant. 28 of 32 made-up cases are right with Bonsai.
- A reply draft learns only greeting, closing and length from Om's changes, not the rest of the style, and does not know earlier emails that the sender did not quote.
- The list of emails to answer does not know which ones were already answered.
- Meetings are found only if a mail names the day and the time in English or as a date. "Next week, afternoon" is not. A mail without a time zone counts as local time.
- Only the main Google calendar is read, not others such as a school or family calendar. The planner and the chat cannot answer questions about it yet.
- The home page shows Slack and GitHub without summaries.
- The planner and the chat cannot answer questions about GitHub yet.
- In a chat, the news agent does not know what was said about email, so "what did they release?" after a question about email fails.
- The chat runs in the terminal. A chat page in the browser needs FastAPI, which Om has not approved yet.
- The routing only just meets its target. Questions about work that do not mention email can go to nobody (ADR 0009).
- Starting the command takes about 6 s of imports on Om's PC, before any model call.
- A crash leaves its tasks `running` until they are old enough to be deleted. The dashboard shows them as `unfinished`.
- The new sorting and the briefing have only been tried on made-up mail, not on the real inbox.
- Adverts without an unsubscribe header or Gmail's promotions label pass as mail from a person. Only the model sorts them.
- A busy day can still have more mail than fits. The briefing says how many were not read.
- The cause of the first failed Gmail question is not confirmed. If it returns, run `harness --check`: it tests the
  connection without showing mail.
- The daily briefing does not include Slack, and the architecture picture of the dashboard does not show it.
- An order in a new wording can still get into a summary without a warning, such as a false bank account.
- White text in an HTML email still reaches the model.
- Answers never repeat a link, also not a useful one such as a video call.
- A briefing takes about 16 s, of which about 6 s is the model. The rest is not profiled yet; about 5 s of it
  passes before the first model call.
- Ollama cloud models are blocked by tag only; a local alias of one would pass.
- The protect_paths hook does not cover the PowerShell tool.
