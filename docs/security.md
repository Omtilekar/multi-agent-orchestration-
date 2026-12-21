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
| Prompt injection in an email | Read-only tools, so worst case is a bad summary; untrusted text labelled in prompts; critic flags it |
| OAuth token theft | Token in gitignored `secrets/`; V2 moves it to Windows Credential Manager |
| Secrets committed | gitleaks in pre-commit and CI; `.gitignore`; staged-file hook |
| Personal data in logs | Log IDs and counts only; test that asserts fixture strings never appear in logs |
| Claude Code reading data | Deny rules + PreToolUse hook on `secrets/`, `data/`, `logs/`, `.env` |

Before making the repo public: run `gitleaks detect` over the full history.
