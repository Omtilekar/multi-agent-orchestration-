# 0006. Gmail without a client library, sign-in in Credential Manager

- Status: Proposed
- Date: 2026-12-22

## Context
The harness must sign in to Gmail once and read mail afterwards. Google's Python libraries would add several packages
and expose every Gmail method, including sending and deleting. The refresh token gives lasting access to the mailbox,
and the project plan puts it in Windows Credential Manager.

## Decision
- Call Google with the standard library. `harness.connectors.gmail.google` is the only module that does, it reaches
  three fixed addresses, and it has no function that writes to Gmail.
- Sign in with Google's desktop flow: system browser, loopback address, PKCE and a random state.
- Keep the sign-in in Windows Credential Manager through `ctypes`. Access tokens stay in memory.

## Consequences
- No new dependency, and no write method of Gmail exists in the code.
- We maintain about 300 lines that a library would cover. If Google changes the flow, we have to follow.
- Real Gmail works on Windows only. Other systems need their own `SignInStore`.
- Credential Manager protects the token from other Windows users and from copied files, not from programs that run
  as the same user.
- A second account needs its own entry name and a way to choose; the classes already take both.
