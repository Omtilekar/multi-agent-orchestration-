# 0002. Personal data stays on the machine

- Status: Accepted
- Date: 2026-12-21

## Context
The harness reads email and other private content. Om's hard requirement is that none of it reaches
a cloud model.

## Decision
All personal content is processed only by local Ollama models. Cloud calls, if ever added, receive
only public inputs (news, weather) behind an explicit setting and never assemble the briefing.
V1 is read-only everywhere.

## Consequences
- Model quality is limited to what fits an 8 GB GPU; the benchmark and evals matter.
- Enforced in code (one LLM client), in review (security-auditor), and in Claude Code settings.
