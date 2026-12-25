# 0015. The home page keeps everything in memory

- Status: Proposed
- Date: 2026-12-25

## Context
Om wants one page instead of opening Gmail, Slack, GitHub and news sites one by one (task 019). It must show mail with summaries and
reply drafts. ADR 0010 made the dashboard plain HTML without scripts, and its database connection only reads.

## Decision
- `harness --home` is a page of its own. The dashboard stays the place for runs and records.
- It uses the server of the dashboard, with its key, random address and content security policy, and has no scripts either. A page that waits for
  something reloads itself. The Copy button sends the draft to the harness, which puts it on the clipboard of the PC.
- Emails, messages, summaries and drafts are only in the memory of the command. Closing it forgets them. The database gets the usual records
  of tasks and calls, without text from emails.
- A model runs only to sort the mail, and when the user opens an email or a headline. Slack and GitHub are shown as they are.

## Consequences
- No new dependency.
- After each start, the mail is fetched and sorted again.
- The page does not reload while the user can type, so a new email shows up only after going back.
- A page that streams its text as the model writes would need scripts, and probably FastAPI.
