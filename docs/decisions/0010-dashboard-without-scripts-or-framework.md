# 0010. The dashboard is plain HTML from the standard library

- Status: Proposed
- Date: 2026-12-25

## Context
The dashboard shows the database, which quotes real email. Any program on the PC, and any web page open in the browser, can
try to reach a local port. The plan names FastAPI for `harness.api`, but it is only installed because ADK needs it, and a
new direct dependency needs Om's approval.

## Decision
- `harness.api.dashboard` uses Python's `http.server` on a random `127.x.x.x` address and a free port. All these
  addresses are this PC, and browsers share cookies between the ports of one address, so a fixed one could leak the key. It only reads: its database connections
  refuse writes.
- Pages are made on the server, without JavaScript. One function builds all HTML and escapes every text. A content security
  policy blocks scripts, pictures and other sites, in case that function has a mistake.
- Each start makes a new secret key. The link that the command prints holds it, and the browser keeps it as a cookie. Requests
  for another host name are refused, so a website cannot reach the page through DNS.
- Search words are sent in a form and kept in memory. The address gets only a number for them, because browsers save addresses
  and can copy them to a cloud account.

## Consequences
- No new dependency, and nothing to build.
- A saved bookmark stops working when the dashboard is closed.
- Lists do not update by themselves: reload the page.
- Chat (M4) and the desktop app (M7) need streaming, so they probably need FastAPI. `Dashboard.respond` does not depend on the
  server, so it can move there.
