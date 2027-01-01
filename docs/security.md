# Security model

> Stub from task 001. Expanded in M1 (tokens) and M3 (prompt injection).

## Boundary
Personal data (email, messages, calendar, memory, briefings) is processed only by the local Ollama
model. Gmail itself receives the search words of each search, except those of the search by meaning. Slack receives none, only which channels are read. Google Calendar receives the title, day and times of a meeting that you add. Gmail receives a reply that you have said yes to. GitHub receives your token, your account name, names of your repositories and the start of the period. The news sites receive plain requests for their public
feeds and for the articles the user opens, or that fit the user's question, and nothing else. The AI of another company receives a public news article only, and only after the user has connected one with an API key (ADR 0021).

## Permissions
| Connector | Scope | Tier | Approval |
| --- | --- | --- | --- |
| Gmail | `gmail.readonly` | read | none needed (read-only) |
| Google Calendar | `calendar.events.owned`, with a sign-in of its own | read, and add one event | a click of the user on Add for each event |
| Sending replies | `gmail.send`, with a sign-in of its own | send one reply | a yes of the user to exactly what the page shows, for each reply (ADR 0029) |
| Slack | `:read` and `:history` of channels, private channels, direct and group messages; `users:read` | read | none needed (read-only) |
| GitHub | fine-grained token: actions, issues, pull requests (read) | read | none needed (read-only) |
| AI news | public websites | read | none needed (read-only) |
| AI of another company | an API key of the user | gets public news articles | the user connects it on the Profile page |
| Any other write action | n/a | write | not available |

## Threats and defences
| Threat | Defence |
| --- | --- |
| Slack text reaching Google | In a chat, the email agent sees the earlier questions, email answers and news answers, but nothing that the Slack agent or the chat agent said, because its search words go to Gmail. What you type yourself can still become a search word |
| Somebody in Slack posing as the user | Lines of the user carry a mark that is removed from every other name |
| An agent that sends mail | None can. The outbox is no tool, and tests notice an agent that imports it. Only the page behind the user's click calls it |
| A reply that is not what the user agreed to | The page shows the prepared reply itself: address, subject and text. It cannot change any more, and the yes names it with a random ID that works once. A change, a second click, or signing out of Gmail or sending needs a new yes |
| An email that steers who gets the reply | Code takes the one address of the email's Reply-To or From header, never a model, and sends no copies. Another address than that of the sender is pointed out. Addresses with letters outside the English alphabet, several addresses, no-reply addresses, newsletters, adverts and suspicious mail get no reply from here |
| An email that steers what the reply says | The user reads it twice: as a draft and before the yes. Doubts of the critic, links and numbers from nowhere are pointed out. A gap in square brackets must be filled in first. A wrong detail that looks right can still be sent |
| A reply sent twice | It is never tried again by itself. If the connection broke in the middle, the page says that nobody can know, and to look in Gmail first |
| Theft of the sign-in for sending | It cannot read, change or delete mail, but somebody who has it could send mail as the user. It is only in Windows Credential Manager, and only once the user has connected it. Programs that run as the same Windows user can still read it |
| A reply sent from the wrong account | Google's page suggests the account that is read, and a reply names a conversation that only that mailbox should have. Not tried with real accounts |
| Prompt injection in an email | Read-only tools, so worst case is a bad summary; sender, subject and body sit in a labelled block, from which the closing tag is removed; sources are filled in by code. An email with a known wording is withheld from every model and listed as suspicious; the critic agent looks for others and adds a note (ADR 0008) |
| Email text posing as part of the briefing | Markdown characters in email text are escaped, so it cannot add headings, pictures or links with another text. A plain web address can still be clickable in some viewers |
| A disguised order to an AI | Look-alike letters, digits as letters, spelled-out words, Base64 and invisible characters are undone before the check. The usual order is also known in seven other languages. Other disguises and languages reach the model, and only the critic agent looks for them (ADR 0024) |
| An agent that does more than it should | `core/rights.py` lists the tools of each agent, all of them read-only. It is checked when the agent is built and before each call. Repeated calls, more than 4 in one try, and more than 60 model calls or 30 minutes of work are stopped. After a refused call it can only give its answer |
| A link in an email that the app repeats as its own advice | Code leaves links out of answers, summaries and briefings. A telephone number or a name without a path stays, so check those in the mail |
| An email that makes the agent drop other emails | The briefing names, by code, the emails from people and programs that were read but not listed |
| Prompt injection in a Slack message or a channel name | As with email: the only tool reads, the text sits in a labelled block, a message with a known wording is withheld and its conversation listed as suspicious, and the critic agent looks for others. An answer with a doubt is not kept in the chat |
| Prompt injection in a news article | The model that reads it has no tools and sees no personal data, so the worst case is a bad summary; the text sits in a labelled block. Lines with a known order to an AI are cut out, headlines with one are not shown to the model, and the summary says so, also with an outside AI |
| Email content reaching the news agent | The planner and the news agent see only the question that the user just asked. In a chat, the news agent also gets its own last answer, but nothing that the email, Slack or chat agent said (ADR 0011). If a question needs both, each gets its part, or the whole question if the part points back to it. Within a question the agents never see each other's results, and code, not a model, puts their answers together (ADR 0009) |
| An email that steers later chats | An answer about email is not kept if the critic doubted an email in it or did not finish its check, and no answer is kept if it holds a known order to an AI; suspicious emails are left out of it. What is kept sits in a labelled block. In a chat, the email agent also sees earlier news answers; its only tool reads mail, so the worst case is a wrong answer or odd search words sent to Gmail. An order that both the rules and the critic miss can still come back in later chats, until it is deleted |
| A headline that steers the news agent | The model that picks headlines has no tools and can only answer with numbers from the list. The worst case is a wrong pick |
| Personal data in a news request | The server is a separate process that gets no settings or data. It reaches only the sites in `sources.py`, and reads articles only by the ID of a listed headline. Which article is opened can depend on the user's question, so a site could guess the topic of interest |
| An email that steers the reply to it | The reply agent has no tools and sees only that email and the user's words, so the worst case is a bad draft, which the user reads before sending. An email with a known order to an AI gets no draft, and the critic looks for others. Links, and numbers that are in neither text, are pointed out. A wrong detail taken from the email itself, such as an account number, is not |
| A draft leaking through the clipboard | It is copied only when the user types `c`, and marked so that Windows keeps it out of the clipboard history and its cloud copy. Other clipboard programs may ignore that, and so does selecting the text in the terminal |
| Terminal codes in an email | Control characters are removed before printing, also for news |
| Private data reaching the AI of another company | One function sends text there, and it takes only an `Article`, which only the news connector makes. Tests notice other code that imports what asks the providers, makes an `Article`, or uses the network. They guard against mistakes, not against somebody who wants to get around them. There is no setting for more. Each send is recorded first and listed on the page |
| The AI of another company keeping or training on the text | It is public. The page says for each company what its terms promise. The company still learns which articles the user opens |
| Theft of the API key | Only in Windows Credential Manager. It goes only to the company that the user chose, without redirects, and none is chosen beforehand. A key that looks like that of another company is not sent, but the keys of Mistral and DeepSeek, and old ones of OpenAI, cannot be told apart. Programs that run as the same Windows user can still read it, so the guide advises a spending limit |
| OAuth token theft | If only one of Gmail and Google Calendar is signed out, Google still lists its access until the other one is signed out too. Refresh token only in Windows Credential Manager, access tokens only in memory. Programs that run as the same Windows user can still read it. The sign-in uses PKCE and a random state |
| A write to Slack | Only scopes that read are asked for, any other grant is refused and ended, and the code can call only methods that read, besides those for signing in and out |
| Theft of the Slack token | Only in Windows Credential Manager. It has no end date, so `harness --logout slack` ends it at Slack too. Programs that run as the same Windows user can still read it |
| GitHub token theft | The token is only in Windows Credential Manager, and only GitHub's API gets it. Tokens that start with anything but `github_pat_` are refused. The harness cannot check the permissions of a token, so the user must keep the form as it opens |
| A write to GitHub | The code has no GitHub request but GET, and the form for the token asks only for read permissions |
| A title on GitHub that gives orders or poses as part of the update | No model reads it. In the terminal it stays on one line; on the page it is escaped, there are no scripts, and links lead only to github.com |
| The daily start | A task in the Windows Task Scheduler, with the rights of the user. It runs one fixed command, and exists only after `--github-daily` |
| A write to Gmail | The sign-in for reading asks only for `gmail.readonly`, and its code has no Gmail request but GET. The one for sending asks only for `gmail.send`, and its code can only send a message. Any other grant is refused |
| A write to Google Calendar | Google has no permission that only adds events to the main calendar, so the token could also change and delete them. Besides signing in and out, the code allows three requests: list events, look at one, add one. No agent has a tool for the calendar, and an event is added only by a form that the user sends. No guests are added or told |
| An email that wants a wrong meeting in the calendar | The model only picks numbers from times that code found. The form shows the words of the email, the day and the time, and the user can change all of it. Title, times, the reminder and an ID that says nothing about the mail are all that is sent. An email with a known order to an AI gets no offer. A sender can still suggest a false meeting, as with any invitation |
| Text of an event acting on the page | Titles and places can come from strangers. They are escaped, no model reads them, and they are not stored |
| Text hidden in an HTML email | Parts hidden with common inline styles are left out, and an email that hides a known order to an AI there, in a comment, or in only one of its versions is withheld. Other hidden text still reaches the model, such as white text, or a plain-text version that says something else than the HTML the user sees |
| Another device, user or website opening the dashboard | It listens on a random `127.x.x.x` address, which only this PC can reach, asks for a key that is new at every start, and refuses other host names. The address is random because browsers send cookies to every port of an address, so another local program could get the key on `127.0.0.1`. Programs that run as the same Windows user can still find the key |
| Email text acting in the dashboard | All text is escaped, there are no scripts, and the content security policy blocks scripts, pictures and other sites. The connection to the database refuses writes. The overview shows no stored text at all |
| Real data in a picture or recording of the dashboard | `harness --dashboard --fake` opens only `demo.db`, which it fills with made-up runs, and says "Made-up data" on every page. A question that you type into another `--fake` command while it is open shows up in it. Pictures of the plain `harness --dashboard` show real data |
| The browser passing on what the dashboard shows | Pages are not cached, titles and addresses hold no stored text or search words, and spell check and translation are switched off. The link to GitHub does not tell that site where the visitor came from. A browser extension can still read the pages |
| The home page shows mail and messages | It uses the server of the dashboard: only this PC, a new key at every start, no scripts, all text escaped. Addresses hold only a code that is new at every start, so the browser history holds no subjects. Links to articles and GitHub open without telling the site where the visitor came from |
| An email that steers its own summary | The summary agent has no tools and sees only that email. One with a known order to an AI is not summed up, and the critic agent looks for others and adds a note |
| An email that plants a false memory | Only the user saves a note. The memory agent has no tools, works only after a click, and fills a text field. It gets no mail that the critic doubts, and a suggested note counts only for that sender. Notes with a known order to an AI are refused. The user can still save a wrong suggestion |
| A private note reaching the sender | A summary and a reply get notes only by address. The reply agent is told to keep them to itself, and code points out telling words of a note in a draft, but not a note in other words. An address can be faked, but the draft goes only to the user, who reads it first |
| An email that uses a note to stay unseen | Nothing is hidden. A mail that a note rules out only loses its mark as important, stays in the list and says why. The relevance agent has no tools, sees only notes and mails that were important, and answers with numbers |
| A note reaching Google or a news site | Agents that search, the planner, the news agents and the outside AI get none. A test notices other code that reads them |
| An email that teaches the AI something wrong | Only a click of the user makes a correction. The matching agent has no tools, sees only subjects of marked mails and new mail of the same sender, in labelled blocks, and answers with numbers. It sees no mail with a known order to an AI, and none that the critic doubted. The worst case is a wrongly marked mail, and only of a sender that the user has marked before |
| The search index giving away mail or messages | It holds no text: only vectors, marks of words made with a key, IDs and times. That is not anonymous: somebody with the file, which also holds the key, could guess topics and test for single words. It is off until the user switches it on. Switching it off, disconnecting an account and "Delete what is saved" delete it |
| The question of a search by meaning reaching Google or Slack | It is compared on this PC. Google and Slack only see which mails and days are read again. For the index, the app reads all mail of the chosen time except adverts, drafts, spam and the trash, so also archived and sent mail |
| An email that steers an answer of the search | One with a known order to an AI is not in the index. The search agent has no tools and sees only the passages that fit, in labelled blocks. The critic agent looks for others and adds a note, code checks numbers, and every answer shows its sources. A false statement in a mail can still become the answer |
| Text of one email in the reply to another one | No model sees an earlier reply. Code takes the greeting, a closing of at most three words and a name, and whether the user writes short forms such as "I'll". A whole greeting is used again only for the same address and the same name, and a closing only after two people got it |
| A form sent by another website to the home page | The cookie with the key is only sent by the page itself (`SameSite=Strict`), and other host names are refused. No form can change mail, messages or repositories. The one that sends a reply also needs the ID of what the user was shown. The ones on the Profile page only start a sign-in or end one, and one in an open mail adds one of the times that were found in that mail to the calendar |
| The Agents tab shows past runs on the home page | Only in the technical mode, with the same server, key and rules as the dashboard, and it only reads. An address holds a run ID or a code for the search words, never the words. The simple mode is there for ease and protects nothing: anyone at the page can switch |
| A secret typed or uploaded on the Profile page | It goes only to the harness on the same PC, from there to Windows Credential Manager, and to the service that it belongs to. It is never shown again, logged, or written to the database. The fields are no password fields, because browsers offer to copy those to a cloud account. Google's downloaded file stays where the browser saved it: the user can delete it |
| Another website starting a sign-in or disconnecting an account | The same rule as for all forms of the home page. A sign-in still needs the user at Google or Slack, and its answer needs a random state |
| Content of an account after it is disconnected | It is taken off the page, with summaries and drafts. Briefings, chats and records in the database stay until they are too old, and so does a `client_secret` file in `secrets/`. What is still being fetched ends in a place that no page shows |
| Somebody posing as an important person | Anyone can send mail under any name, so the Profile page advises an address. An address can be faked too, though Gmail sorts out most of that. Being important only marks a mail: adverts and mail with a known order to an AI are never marked, and the critic reads it like any other |
| What a pop-up leaves behind | Windows keeps it in its notification centre for up to an hour, and can show it on the lock screen. It says only how many are new and who they are from. Its link has no key |
| A name in a pop-up that acts as a command | The text reaches PowerShell only through environment variables, and is set as plain text |
| The microphone listening when it should not | It is opened only after a click on "Ask by voice" or a key press in `harness --voice`, with a tone, until a pause and for 30 seconds at most. There is no wake word. Windows shows its microphone sign meanwhile |
| Sound of the user leaving the PC or staying on it | It is only in memory and goes only to the speech models on this PC. It is never saved or logged. The question as text is stored like a typed one |
| An answer that others overhear | It is read aloud only after a click or a key press, can be stopped, and the page says that anyone near can hear it |
| A changed speech model | Each file is asked for at a fixed version and used only if its SHA-256 is the one that we tried. huggingface.co learns the address of the PC and which files it gets, and nothing else |
| A mail that gives orders by voice | What is read aloud is written by code from the checked results, with the notes of the critic. The microphone is off while an answer is read |
| A changed setup file | It is not signed, so nobody can check who made it: only use one that comes straight from this project. It holds the exact packages of `uv.lock`, compared with their hashes. winget checks the download of Ollama |
| The app running without a window | It opens only for the icon or, if the user chose so, for the start of Windows. The page and the uninstaller close it. The signals between two starts hold no data, and any program of the same Windows user could send them: they can only show the page to the user, or close the app |
| Prompts or mail in a trace | Traces hold only names from our code, times, token counts and error classes, and stay in the database. ADK and other libraries cannot write into them, and nothing sends them. The file that the user can save holds the same |
| Secrets committed | gitleaks in pre-commit and CI; `.gitignore`; staged-file hook |
| Personal data in logs | Log IDs and counts only; test that asserts fixture strings never appear in logs |
| Email text in an error message | `ModelTool` replaces any exception of a tool with a `ToolError` that names only the tool and the exception class; tool names that the model made up are neither logged nor stored |
| Email text piling up in the audit log | Tool results stored only as a hash; arguments kept only for our own tools, cut to 500 characters. The model writes those, even ones the tool refuses, so they can still quote an email |
| Claude Code reading data | Deny rules + PreToolUse hook on `secrets/`, `data/`, `logs/`, `.env` |

## What the database holds
What the AI should remember is kept in the table `notes`, only on this PC, until the user deletes it or its time is over (ADR 0023): the text, whom it is about, and whether the AI suggested it. "Delete what is saved"
deletes the notes, disconnecting Gmail keeps them. An answer in the chat can have repeated one, which `/forget` deletes.

What the user corrects on the home page is kept in the table `feedback`, only on this PC, for 180 days and at most 1000 entries (ADR 0022): a mail marked as important or not, a rated summary with its text, and a
reply that was copied or sent, as the AI wrote it and as the user left it. Each has the address of the sender, the subject and the ID of the mail, but never the mail itself. "Learn from my corrections" on the Profile page
switches this off, and "Forget all of it", "Delete what is saved", disconnecting Gmail and `harness --logout gmail` delete it. Connecting another Gmail account without disconnecting the first one does not. No outside AI gets any of it.

The search by meaning (ADR 0025) keeps its index in the tables `search_documents` and `search_passages`, if it is switched on: no text, but vectors and keyed marks of words, with the ID and time of
each mail, day of a Slack conversation and note, for as many days as the user chose. The questions are in the list of tasks, like all others, and the answers are only in memory.

Other reply drafts, those of `--reply` and `/reply`, and the ideas for all of them are never stored. Of a reply that was sent, the records hold only the ID of the email that it answers, and when. The home page keeps emails, messages, calendar events, summaries and drafts in memory until it is closed,
and forgets an email older than the chosen number of days at the next refresh, unless you drafted a reply to it.

Commands with `--fake` keep everything in `demo.db` instead. It holds no real mail, but the questions that you type. Only commands with
`--fake` delete its old rows, and `harness --dashboard --fake` empties it.

For each article sent to an outside AI, the database keeps its title, the name of the AI, the length and the time. These rows are deleted like all others.

The settings of the home page are kept until they are changed: a name for the greeting, how often to update, how many days to show, the cards, the important people (names and addresses), the mode and its options for the AI, and the Client ID of the Slack app, which is not a secret.

So are the IDs of the mails that you ticked as read, without anything else about them, until you disconnect Gmail.

"Delete what is saved" on the Profile page deletes all past questions, briefings, chats, corrections, notes and records, but not these settings and the sign-ins.

`harness.db` is personal data: tool arguments (such as a Gmail search) and task goals (which can quote a
request, up to 1000 characters) are stored as text. So are briefings: summaries, senders, subjects and quoted deadlines, but not
the text of an email. So are chats: your questions, the answers with senders, subjects, Slack channels and summaries, and a vector of each, from which parts of the text could be guessed. `/forget` in the chat deletes them, but not the questions in the list of tasks and the search words in the audit log. An open chat deletes old rows once a day. An answer that repeats an older one counts from its own day. Critic flags hold only email IDs and our own words. Summaries are cut to 300 characters and quoted deadlines to 100, so a short email can still be quoted. It is not encrypted. Each question to the harness first deletes rows older than
`HARNESS_RETENTION_DAYS` (default 30) and rebuilds the file, so their text is gone from it. If the harness is not started,
nothing is deleted. Backups and the drive itself can still hold older copies.
`github-update.html` in the same folder is the last GitHub page, with titles from private repositories. The next one replaces it,
`--github-logout` and disconnecting GitHub on the Profile page delete it, and so does a start of the harness once it is older than `HARNESS_RETENTION_DAYS`. The database holds no titles from GitHub.

A result hash is not anonymous: a short result can be guessed from it.

Keep `HARNESS_DATA_DIR` at `data/`. The Claude Code deny rules and hook do not cover another folder, and a
synced one (such as OneDrive) would copy the database off this machine.

Before making the repo public: run `gitleaks detect` over the full history.

Uninstalling the app asks whether to delete the sign-ins and the folder `data/` too. If the answer is no, both stay on the PC.
