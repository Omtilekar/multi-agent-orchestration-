# 0016. Settings and sign-ins on the home page

- Status: Proposed
- Date: 2026-12-25

## Context
Om wants the home page to update by itself every hour, a Profile page with settings, and people without technical knowledge to connect
their accounts (task 020). Until now settings were in `.env`, and accounts were connected in the terminal.

## Decision
- What a user chooses on the page is saved in the table `settings` of the database, as one `HomeSettings` in JSON. `.env` keeps what belongs to
  the installation, such as the model.
- The page uses the sign-ins of the connectors, with the same permissions and the same entries in Windows Credential Manager. Google's file for
  the sign-in is uploaded to the harness on the same PC, and only what is needed from it goes to Credential Manager.
- The Client ID of the Slack app is not a secret. It is saved in the same table once a sign-in with it worked.
- A thread of the harness looks at the clock every 20 seconds, instead of the browser: the feed is up to date even if no page is open.
- Still no scripts. While the harness waits for a sign-in, the page reloads itself.

## Consequences
- No new dependency and no new permission.
- Each person still needs their own access at Google and Slack, because the harness has no app that Google has checked. For reading Gmail, Google asks such an
  app for a review and a security assessment every year, and lets an unchecked one have 100 users.
- With hourly updates, the model sorts the mail again whenever there is a new one.
