# Architecture

> Stub from task 001. Filled in during M0-M1. Source of truth for the plan:
> [project plan](https://claude.ai/artifact/MUHehUx3vs653iyosRoBat).

## Overview
A modular monolith with plugin-ready interfaces. One planner routes each request to read-only
specialists; their typed results pass through a critic before a synthesizer writes the answer.
All agents share one GPU scheduler, one SQLite task board and one audit log.

## Data flow and the local boundary

```mermaid
flowchart LR
    subgraph Local machine
        GM[Gmail API<br/>gmail.readonly] --> EC[Email connector]
        SL[Slack API<br/>read scopes] --> SC[Slack connector]
        EC & SC --> SP[Specialist agents]
        PL[Planner] --> SP
        SP --> CR[Critic]
        CR --> SY[Synthesizer]
        SY --> BR[(Briefing + memory<br/>SQLite)]
        SP & CR & SY & PL --> LLM[GPU-locked LLM client]
        LLM --> OL[Ollama :11434]
        SP & CR & SY & PL --> AU[(Audit log)]
    end
    GM -. OAuth over HTTPS .- G((Google))
    SL -. OAuth over HTTPS .- S((Slack))
```

A reply leaves the machine only after a yes of the user to exactly that reply (ADR 0029). Only five kinds of calls leave the machine by themselves (`harness --home` makes all five at its start, and again every hour): requests for public news (`harness --news`, and questions about news), which hold nothing personal,
the GitHub API calls of `harness --github`, the Slack API calls, which name only the channels, threads and people to read, the Google Calendar API calls (what the user adds goes there: title, day and times), and the Gmail API call, to fetch your own mail. The Gmail call carries the model's search words, which can
quote an email or an earlier chat, to Google. No model call leaves it, with one exception that is off at first: if the user connects the AI of another
company, the news articles that they open on the home page go there (ADR 0021). Switching the voice on downloads the speech models from huggingface.co. Installing the AI from the home page downloads Ollama through winget, and the model through
Ollama. All of that happens only after a click, and holds nothing personal.

## Modules
| Package | Owns |
| --- | --- |
| `harness.agents` | ADK planner, specialists, critic, synthesizer |
| `harness.connectors` | Auth + read-only tools per data source |
| `harness.llm` | LiteLlm wrapper, GPU lock, audit hook |
| `harness.core` | Task board, job queue, audit log, scheduler |
| `harness.memory` | Finds earlier chat turns for a new question, holds the notes of the user, and the index of the search by meaning |
| `harness.voice` | Microphone, speakers and the speech models, on the processor. Knows no agents |
| `harness.storage` | Repositories over SQLite |
| `harness.schemas` | Pydantic messages and results |
| `harness.api` | The home page and the dashboard; later the backend of the chat and desktop app |

## Settings
Settings are environment variables. Each harness entry point must call `harness.env.load_env()` once at startup,
which fills in what the shell has not set from `.env` in the project root. Only `HARNESS_*` and
`OLLAMA_API_BASE` are taken from the file, so it cannot turn on a proxy or a cloud key.
ADK's own `adk web` and `adk run` commands load the whole file instead, so do not use them. Importing
`harness` never reads the file, so unit tests do not depend on it.

## Model calls
Agents use `harness.llm.LocalLlm`, never `LiteLlm` directly.
- **Local only:** accepts `ollama_chat/<model>` names (no Ollama `:cloud` tags) and loopback URLs.
  Proxies, redirects, LiteLLM's price-list download, and LiteLLM globals or request options that could
  redirect or copy a prompt are switched off or refused. LiteLLM's Windows package has damaged
  tokenizer files that it would replace by downloading, so the harness repairs copies in the temp folder.
- **Thinking:** off unless `HARNESS_THINK=true`. The choice is sent with every call, because Ollama lets a
  thinking model think when it is missing.
- **Errors:** failures surface as `ModelCallError` with only the error type and status code. ADK logs
  exceptions with tracebacks, and provider messages can quote the prompt.
- **Small model:** off unless `HARNESS_SMALL_MODEL` is set. `llm/model_choice.py` lists the agents that may use it, and `Run.ask` asks the main model if it gives no usable
  answer (ADR 0027, [model-choice.md](model-choice.md)).
- **GPU lock:** one call at a time per process, first come first served, across threads and event loops.
  It is released before a complete response is handed to ADK, because ADK runs tools at that point and
  a tool may call a model. Partial stream chunks arrive while it is held.
- **Record:** each call emits one `ModelCallRecord` (run ID, model, status, timings, token counts; no
  text) to the recorder that `LocalLlm` requires. `run_context(run_id)` sets the run ID.

## The two graphs
`harness.agents.flow` connects the agents as ADK graph workflows. A question for the email agent runs `email -> critic`, a briefing runs
`email -> critic -> synthesizer`. The critic can send the work back to the email agent at most twice. The steps hand
emails to each other in memory, not through ADK events. Each agent has its own task on the board.

## Planner
`harness.agents.planner` reads a typed question and returns a `Plan`: the email, Slack and news agents, one or more of them, or nobody.
`harness.agents.dispatch` runs the plan, one agent after the other, and gives each agent its own part of the question. The agents
never see each other's results, so no email or Slack content reaches the news agent. Code shows their answers side by side. If one
agent fails, the other answer is still shown (ADR 0009). The model hears of Slack only if the question has a word such as Slack, channel or thread. `uv run python evals/routing.py` measures the routing with the real model.

## Email agent
`harness.agents.email` reads the mail and drafts an `EmailReport` (`items`, `answer`, `confidence`). For a question it
searches with `search_emails`. For a briefing, code does the search and the agent only sorts. The mail comes from an
`Inbox`: real Gmail ([connectors.md](connectors.md)) or the made-up one.

- **Code does the exact parts.** The tool says "yesterday" or "3 days ago" next to each email and numbers the
  emails. The model answers with numbers, and code fills in the IDs, senders and dates. Deadlines are
  quoted from the email and dropped if the email does not have those words. If they name today, tomorrow or a
  weekday, code works out the day, and what is due by tomorrow becomes `urgent`.
- **Who sent it.** Code marks each email as `person`, `automated`, `bulk` or `advertising`, from its headers and Gmail's
  promotions label. `harness.agents.sorting` uses that: advertising is never `urgent` or `reply`, and bulk mail only
  if it quotes a deadline.
- **Text budget.** Ollama drops the start of a prompt that is too long, so the emails in one prompt together get
  only what `HARNESS_NUM_CTX` leaves free. Bulk mail and adverts get what other mail leaves. Emails that do not fit are
  counted in `left_out` (adverts in `adverts_left_out`), and the task ends as `partial`. Matches that Gmail found but
  the connector did not read count too.
- **Confidence** has a limit set by code: `medium` if any mail was left out, `low` if more was left out than read.

## Slack agent
`harness.agents.slack` answers a question about Slack with one tool, `search_slack` ([connectors.md](connectors.md), ADR 0014). The
model sees whole conversations with a number, and code fills in names and dates. Code checks each draft: searched first, only
conversations that were shown, no made-up numbers. After at most two retries, the critic agent reads what was shown for orders to an AI.
Without a question, `harness` asks this agent as well once Slack is connected. The briefing does not include Slack yet.

## Critic
`harness.agents.critic` checks each draft in three ways (ADR 0008).

1. **Shape and facts, by code:** the answer fits the schema, the agent searched first (unless it declines to change
   something), it uses only emails it was shown, categories fit the sender, and summaries have no number of three or
   more digits that the email lacks. A draft that fails goes back with the reasons. After two retries, code corrects
   what it can and adds a warning. An answer without a usable shape fails the run.
2. **Known orders to an AI, by code:** `harness.core.injection` knows the usual wordings. The text of such an email is
   withheld from every model, and the email is listed as `suspicious`. A wording that people also use with each other
   only puts the email in doubt.
3. **Other orders to an AI, by the critic agent:** it reads the rest of the emails once per run. If it doubts one, the
   answer says so, but nothing is hidden or sorted anew, because a small model can be wrong. If this check fails, the
   answer comes with a warning.

## Synthesizer and briefing
`harness.agents.synthesizer` writes only the opening sentence of a briefing, from the checked summaries of what is urgent,
or of the rest if nothing is. If it uses a
number that is not in them, it gets two more tries, and then the briefing goes without. `harness.agents.markdown` writes
the rest: order, senders, dates, deadlines, notes on what was not read, and the emails from people and programs that the
email agent read but did not list.

`harness --briefing` covers the mail since the last saved briefing, at least since yesterday and at most seven days. It
saves one briefing per day in the table `briefings`. A second run on the same day replaces the first. Made-up
briefings are not saved.

## Tools
- **Tools of any agent** are wrapped in `harness.agents.tools.ModelTool`, because ADK would send the model
  the `repr` of a Pydantic result, pass on arguments of the wrong type, and log the message of any exception.
  A tool that code calls for an agent goes through `harness.core.audit.audited_call`, so that it is recorded too.
  A failing tool surfaces as `harness.core.errors.ToolError`, which names only the tool and the exception
  class. The audit log records that class.
  `LocalLlm` writes nested tool types out in full, because Ollama drops JSON schema references.

## Guardrails
None of these depends on the model (ADR 0024).

- **Rights** (`core/rights.py`): the tools of each agent. `Run.agent` refuses any other, and `GuardPlugin` checks again before each call.
- **Limits** (`core/guard.py`): `GuardPlugin` counts the tool calls of one `Run.ask` and refuses repeated ones. After that, or in the last model call, the agent has no tools and can only answer. `Budget` counts the model calls and seconds until the
  open tasks of a run are done.
- **Orders to an AI** (`core/injection.py`): undoes disguises and names the reason. `connectors/gmail/message.py` looks for them in hidden HTML.
- **Answers** (`core/answers.py`): takes links out of what a model wrote. `Run.cleaned` also records it.
- **Attacks** (`evals/attacks.json`): made up, used by `tests/unit/test_attacks.py` and, with the real model, by `evals/attacks.py`.

What was stopped is a critic flag: `withheld`, `doubtful` or `blocked`. `api/home/protection.py` shows them.

## Reply agent
`harness --reply [name or topic]`, or `/reply` in a chat, drafts an answer to one email for the user to copy (`harness.agents.reply`).
No model picks the email: code lists them and the user types a number. The agent has no tools and works in two steps:

1. It reads the email without the user's idea, and lists what the email asks. If there is no idea, code writes the reply from that, with a
   gap in square brackets for each question.
2. It gets the email and the rough idea, and writes one sentence for each point of the idea, next to the words that it is about. Code drops a
   sentence whose words the user did not type, and sends the draft back if a part of the idea has no sentence. The questions of the email
   are listed below the draft, so the user sees what it leaves open.

When it wrote the whole reply at once, Bonsai promised things that the user had not said, or asked the questions of the email back. When it
answered question by question, it left out parts of the idea.

- **Checks:** a draft with a number from nowhere goes back at most twice, then ships with a note. So does one that
  makes "you" or "I" of a "he" or "she" in the idea (in English). Greeting and signature come from step 1. The critic
  agent looks for orders to an AI in the email first. An email with a known one gets no draft.
- **Changes:** the agent gets its last draft and the wish, and writes the whole reply again. Code cannot check
  these sentence by sentence.
- **Nothing is kept,** except a draft that is copied or sent on the home page (ADR 0022): the idea and the draft are neither stored nor remembered by the chat. The records hold only that a draft was made
  and the words that the email was searched with.
- **Copying** (`harness.clipboard`, Windows only) marks the text so that Windows keeps it out of the clipboard history and its cloud copy.

## Chat and memory
`harness --chat` answers one question after the other (ADR 0011). Each question is a run of its own: `harness.memory` finds the earlier turns that it
may refer to, the planner and the agents run as for a single question, and the answers are saved as one `ChatTurn`.

- **Context:** the last turns of this chat, and older ones that resemble the question. `harness.agents.chat` decides
  what each agent gets of them. The news agent never gets more than its own earlier answer.
- **Chat agent:** in a chat, it gets the parts that the planner sorts as "other". It has no tools, and code adds that nothing was looked up.
  If the answer may be in the user's email, the email agent gets the question instead.
- **Follow-ups** that the planner cannot place go to the agents that answered before.
- **Vectors:** `harness.llm.LocalEmbedder` calls Ollama's `/api/embed` with `HARNESS_EMBED_MODEL`, under the GPU lock and with a
  `ModelCallRecord`. The vector of a turn is made together with that of the next question.
- **Made-up chats** (`--fake`) are saved too, in `demo.db`, so they never mix with real ones.

`uv run python evals/chat.py` measures the routing of follow-ups and the memory with the real models.

## Search by meaning
The Search page, or `harness --search "<question>"`, answers a question from the user's own mail, Slack and notes, also if they use other words (ADR 0025). It is off
until the user switches it on for 30, 90 or 365 days.

- **Shelves** (`harness.memory.library`): mail, days of Slack conversations, and notes, each cut into passages of at most 900 characters in the same way every time. Adverts,
  quoted earlier mails, and what holds a known order to an AI get no passage.
- **Index** (`harness.memory.search`, `harness.storage.search`): for each passage a vector and keyed marks of its words, never text. The home page adds what is new after
  every refresh, 16 passages per model call, so that the agents do not wait long. Each document has a fingerprint, so only changed ones are read by the model again.
- **Finding:** similarity of the vectors plus a share for equal words, rare ones counting more. If a note fits, such as "Maria: my landlord", the question is
  asked once more together with it. At most 5 passages, 2 per document. Their text is read again from Gmail, Slack or the notes, so what was deleted there is not found.
- **Answer** (`harness.agents.search`): the critic looks for orders to an AI first. The search agent has no tools, sees the numbered passages, and gives its answer with the
  numbers that it used. An answer without a source is not shown, and one with a number from nowhere goes back at most twice, then carries a note. If nothing fits, no model is asked.
- **Page** (`api/home/finder.py`, `search_page.py`): the sources show before the answer is ready.

`uv run python evals/search.py` compares it with a search by equal words, and checks the answers.

## Voice
The Talk page, or `harness --voice`, answers a spoken question aloud (ADR 0028, [voice.md](voice.md)). It is off until the user switches it on, which downloads the speech models.

- **Sound** (`voice/sound.py`): microphone and speakers through Windows' `winmm`, in blocks of 0.1 s. Nothing is written to a file.
- **Listening** (`voice/talk.py`): a tone, then the recording until a pause of 1.2 s, or 30 s at most. The model loads while the user speaks.
- **Answer** (`agents/aloud.py`): the planner and the agents run as for a typed question, or for a briefing if the question asks for one. Code turns their results into sentences, with the warnings
  of the critic. No model writes for the voice.
- **Speaking:** sentence by sentence, the next one is made while one is played.
- **Page** (`api/home/talker.py`, `talk_page.py`): shows the recognized question and the answer as text too. The user can stop, correct the question by typing, and hear the answer again.
- **Memory:** the speech models are dropped after each talk. The page keeps the last talk until it is closed.

`uv run python evals/voice.py` asks made-up questions with a synthetic voice through the real models. `bench/speech.py` compares speech models.

## News agent
For a question, the agent first picks the headlines that fit, by number. If the user asks what a story is about, at most two articles are
then summarized as below. The model that reads an article does not get the question.

`harness --news` lists headlines without a model call. When the user picks one, `harness.agents.news.summarize_article`
makes a `NewsSummary` from that one article, as one task. Code calls the tools of the news MCP server
([connectors.md](connectors.md)); the agent itself has none, because the article is untrusted. An article that is longer
than the context is cut, and the summary says so.

## GitHub update
`harness --github` prints what is new and what waits for the user, `--github-page` shows it as a page in the browser (ADR 0013). No
model takes part. `harness.core.github_update` records it as one task. `harness.api.github_page` writes the text and the page.

- **Period:** since the last `--github-page` that worked, at least a day and at most a week.
- **Every day:** `harness.core.daily` makes a task in the Windows Task Scheduler that starts `--github-page` without a terminal. If the
  PC was off or asleep, Windows starts it later. The harness waits up to about 4 minutes for the internet. If it fails, the page says why.

## Home page
`harness --home` serves `harness.api.home` to the browser on this PC until Ctrl+C (ADR 0015), with the server of the dashboard.

- **`desk.py`** gets mail, news, GitHub and Slack in threads, each in a `Slot` of its own, so one that fails does not hide the others. A page that
  still waits for something reloads every 2 seconds, others every 5 minutes. `keep_updated` fetches everything again as often
  as the user chose, every hour at first, also while no page is open. A part that failed is tried again after 5 minutes, three times at most.
- **Mail:** the last three days, or what the user chose. The email agent and the critic sort it as for a briefing (`flow.sort_mail`), and `urgent` and `reply` count as
  important. The same emails are sorted once a day. `harness.agents.summary` sums up an email when it is opened, and `ReplyWriter` drafts the reply.
- **Sending a reply** (`approve_page.py`, `core/approval.py`, ADR 0029): "Check and send" makes a `NewReply` that cannot change, and the page shows it with "Yes, send it". `Approvals` hands
  it out once, for the ID that was shown. `Desk.send_reply` is the only caller of the outbox. `accounts.Extra` is for what can be connected and has no card.
- **News:** headlines first. An article is summed up when its headline is opened.
- **Outside AI** (`outside.py`, ADR 0021): the user can connect the AI of another company, which then sums up the opened articles. `harness.agents.outside` is the
  gate: it takes only an `Article`, records the send in the table `outside_sends`, and asks through `connectors/outside_ai`. If that fails, the local AI does it.
- **Calendar** (`calendar_page.py`, ADR 0019): the next 30 days. `harness.core.times` finds the days and times in each mail from a person or a program and works
  out when they are. `harness.agents.meetings` asks the model only which of them are meetings, by number. The page offers those as a form, and only
  a click on Add sends one to the calendar, with a reminder 10 minutes before. If no calendar is connected, no model looks for meetings.
- **GitHub and Slack:** no model takes part. The page does not count as the daily GitHub update.
- **Profile** (`profile.py`, ADR 0016) changes `HomeSettings`, saved in the table `settings`, and connects accounts through `accounts.py`, which calls the
  sign-ins of the connectors. A new card needs a value in `Card`, a slot in `desk.py`, and a card and a page in `pages.py`.
- **Read** (`Desk.mark_read`): the checkbox of a mail. The IDs of ticked mails are saved in the table `settings`, the newest 2000. Gmail is not told,
  because the harness cannot change anything there. Important mail always has a star.
- **Important people** (`pages.important_ids`): code marks mail and Slack messages of the people that the user named, whatever the model says, but no
  adverts and nothing suspicious.
- **Memory** (`memory.py`, `harness.memory.notes`, ADR 0023): `NoteBook` holds notes that only the user saves, and decides which agent gets which. The page `/profile/memory`
  shows all of them. In an open mail, `harness.agents.remember` suggests one after a click. No agent that searches or reads news gets any.
  After sorting, `harness.agents.unconcerned` says which important mails a note such as "I left the chess club" rules out: first which notes rule something out,
  then which mails are about that, by number. The mail stays in the list. A mark of the user goes first, and the important people too.
- **Learning from corrections** (`agents/lessons.py`, ADR 0022): the user marks a mail, rates a summary or changes a draft before copying it, and `FeedbackRepository` keeps
  that. The model is not changed. After sorting, `harness.agents.alike` says which new mails are of the same kind as a marked one of the same sender, by number, and
  code gives them its mark. For summaries and replies, code reads a habit out of the corrections, such as a shorter length, and says it in our words.
  `uv run python evals/feedback.py` compares sorting with and without marks.
- **Pop-ups** (`notices.py`, `harness.notifications`, ADR 0017): `Desk.changed` calls `Notices.check` when a part is new and every 20 seconds.
- **Two modes** (ADR 0020): `Desk.technical` holds the switch of the Profile page and the options that only the technical mode has, saved as `technical`
  in the table `settings`. `with_options` lays them over the settings of the installation for each run. `words.py` says what went wrong in the simple mode.
- **Agents tab** (`agents.py`), only in the technical mode: `HistoryRepository.agents` tells what each agent does, and the pages of the dashboard are shown under
  `/agents`, in the frame of the home page (`HomeShell`).
- **Without a terminal:** `harness.start` is what the icon runs. `core/one_copy.py` lets a second start wake the first, `core/windows_start.py` holds the
  choice to open with Windows, and the page has a Quit button (ADR 0018).
- **The AI:** `llm/setup.py` finds out whether Ollama and the model are there, and `/ai` (`engine.py`) installs them after a click.
  `core/hardware.py` reads the memory of the PC and its graphics card, and `llm/choices.py` suggests a model from that. The choice is saved in the table `settings` and
  counts for the home page from the next run on; the commands take `HARNESS_MODEL`.
- **Setup file:** `packaging/windows` builds it, with its own Python ([development.md](development.md#the-setup-file-for-windows)).
- **Copy** puts the draft on the clipboard through `harness.clipboard`, because the page has no scripts.

## Dashboard
`/` is an overview for people who do not know the project: the architecture, counts of the last seven days, how it was built. It
holds no stored text. `project.py` has its words and numbers, `pictures.py` draws them as SVG, and a test compares the roadmap and
the results with the documents. The other pages below show the records.

`harness --dashboard --fake` is the version to show to others. `demo.py` fills `demo.db` with sample runs, and its button plays
one as if it happened now, without a model.

`harness --dashboard` serves `harness.api.dashboard` to the browser on this PC until Ctrl+C (ADR 0010). `storage.history` reads
the records, `app.py` picks the page, `pages.py` and `html.py` write it, and `server.py` checks who asks.

- **Runs** are put together from the tasks, calls and critic flags with the same run ID. A task that is still open after an
  hour without activity shows as `unfinished`: its run probably crashed.
- **Search** finds a record that holds all the words, in any order. A run is found through any of its records.
- **Critic flags** hold the kind, the ID of the email and our own words, never email text. Sender and subject come from the
  saved briefing, so they show only for runs that saved one. Runs from before task 013 have no flags.

## Database
One SQLite file, `harness.db` (`demo.db` for all runs with `--fake`) in `HARNESS_DATA_DIR` (default `data/`; a relative folder starts at the project
root). Each entry point opens `Database(database_path())` once and builds the repositories on it. Every
transaction uses its own connection, so threads and event loops can share them. Writers of one process take turns in the order they asked. Schema changes are
appended to `_MIGRATIONS` in `harness.storage.database` and run at the next start.

- **Audit log:** `AuditRepository` is the recorder for `LocalLlm`. Tool calls are written by
  `AuditPlugin(audit)`, which must be the first plugin of every ADK runner. Without it, tool calls are not
  recorded. Arguments are kept only for our own tools (`FunctionTool`), so an agent's final answer is
  recorded without its text. If a record cannot be written, the harness logs an error and the run goes on.
- **Traces** (ADR 0026): `core/tracing.py` records each step of a run as an OpenTelemetry span in the table `spans`. `Run.begin` starts the step of an agent, `Run.ask` a turn,
  and `LocalLlm`, `LocalEmbedder`, `AuditPlugin` and `audited_call` those below it. `core/traces.py` builds the tree and the sums that the page of a run shows, and the file to save.
  A step may hold only names from our code, times and counts.
- **Critic flags:** `Run.flag` records what the critic found. A failed write does not stop the run.
- **Task board:** `TaskBoard` tracks each agent's work in a run: queued, running, then done, partial,
  failed or cancelled. `start()` succeeds for only one caller.

- **Retention:** each entry point calls `harness.core.retention.delete_old_records` once at startup, before the
  run. It deletes model calls, tool calls, critic flags, tasks, briefings and chats older than `HARNESS_RETENTION_DAYS` (default 30, at
  least 1), including tasks a crash left `running`, corrections older than 180 days, parts of the search index older than 365 days, and notes whose time is over. It then rebuilds the file with `VACUUM`,
  because SQLite leaves the text of deleted rows in it, and its `secure_delete` option misses some copies.
  A new table that holds personal data must be added there. The table `settings` is kept until the user changes it.

## Decisions
- [0001 Use Google ADK, pinned](decisions/0001-use-google-adk.md)
- [0002 Local-only data boundary](decisions/0002-local-only-data-boundary.md)
- [0003 SQLite behind a repository layer](decisions/0003-sqlite-repository-layer.md)
- [0004 uv for packaging](decisions/0004-uv-for-packaging.md)
- [0005 bonsai-2:9b as the default local model](decisions/0005-bonsai-default-local-model.md)
- [0006 Gmail without a client library](decisions/0006-gmail-without-client-library.md)
- [0007 AI news through a local MCP server](decisions/0007-ai-news-through-local-mcp-server.md)
- [0008 How the critic treats orders to an AI](decisions/0008-critic-and-orders-to-an-ai.md)
- [0009 The planner returns a plan, and code runs it](decisions/0009-planner-returns-a-plan.md)
- [0010 The dashboard is plain HTML from the standard library](decisions/0010-dashboard-without-scripts-or-framework.md)
- [0011 The chat remembers whole answers](decisions/0011-chat-memory-of-whole-answers.md)
- [0013 The GitHub update is made by code](decisions/0013-github-update-by-code.md)
- [0014 Slack through the user's own app](decisions/0014-slack-with-the-users-own-app.md)
- [0015 The home page keeps everything in memory](decisions/0015-home-page-in-memory.md)
- [0016 Settings and sign-ins on the home page](decisions/0016-settings-and-sign-in-on-the-page.md)
- [0017 Pop-ups through Windows PowerShell](decisions/0017-pop-ups-through-windows-powershell.md)
- [0018 One setup file for Windows](decisions/0018-setup-file-for-windows.md)
- [0019 The user can add a meeting to their calendar](decisions/0019-user-adds-meetings-to-the-calendar.md)
- [0020 Two modes in one app](decisions/0020-two-modes-in-one-app.md)
- [0024 Guardrails that do not depend on the model](decisions/0024-guardrails-in-code.md)
- [0021 An outside AI for public news only](decisions/0021-outside-ai-for-public-news-only.md)
- [0022 The AI learns from corrections](decisions/0022-learning-from-corrections.md)
- [0023 The agents remember notes that only the user saves](decisions/0023-notes-that-only-the-user-saves.md)
- [0026 Traces with OpenTelemetry, only on this PC](decisions/0026-traces-with-opentelemetry-on-this-pc.md)
- [0027 A small model for easy work, off unless the user sets one](decisions/0027-a-small-model-only-if-the-user-sets-one.md)
- [0028 Speech on the processor, with models that the user downloads](decisions/0028-speech-on-the-processor.md)
- [0029 A reply is sent after a yes to exactly that reply](decisions/0029-send-a-reply-after-a-yes.md)
- [0025 Search by meaning, with an index that holds no text](decisions/0025-search-index-without-text.md)
