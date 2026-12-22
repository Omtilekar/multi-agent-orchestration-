# Security model

> Stub from task 001. Expanded in M1 (tokens) and M3 (prompt injection).

## Boundary
Personal data (email, messages, calendar, memory, briefings) is processed only by the local Ollama
model. A cloud model may only ever receive public inputs (news, weather), behind an explicit setting.

## Permissions (V1)
| Connector | Scope | Tier | Approval |
| --- | --- | --- | --- |
| Gmail | `gmail.readonly` | read | none needed (read-only) |
| Slack (M8) | channel/DM history, users (read) | read | none needed (read-only) |
| Any write action | n/a | write | not available in V1 |

## Threats and defences
| Threat | Defence |
| --- | --- |
| Prompt injection in an email | Read-only tools, so worst case is a bad summary; sender, subject and body sit in a labelled block, from which the closing tag is removed; sources are filled in by code; critic flags it (M3) |
| Terminal codes in an email | Control characters are removed before printing |
| OAuth token theft | Token in gitignored `secrets/`; V2 moves it to Windows Credential Manager |
| Secrets committed | gitleaks in pre-commit and CI; `.gitignore`; staged-file hook |
| Personal data in logs | Log IDs and counts only; test that asserts fixture strings never appear in logs |
| Email text piling up in the audit log | Tool results stored only as a hash; arguments kept only for our own tools, cut to 500 characters; tool names cut to 100. A search can still quote an email |
| Claude Code reading data | Deny rules + PreToolUse hook on `secrets/`, `data/`, `logs/`, `.env` |

## What the database holds
`harness.db` is personal data: tool arguments (such as a Gmail search) and task goals (which can quote a
request, up to 1000 characters) are stored as text. It is not encrypted and nothing deletes old rows yet.
A result hash is not anonymous: a short result can be guessed from it.

Keep `HARNESS_DATA_DIR` at `data/`. The Claude Code deny rules and hook do not cover another folder, and a
synced one (such as OneDrive) would copy the database off this machine.

Before making the repo public: run `gitleaks detect` over the full history.
