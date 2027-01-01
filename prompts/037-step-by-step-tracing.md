# 037: Step-by-step tracing

Status: done
Branch: claude/project-thread-2kb6rt (built on task 036)
Milestone: asked for by Om, outside the roadmap

## Goal
For each question, the user sees every step of each agent, with its time and tokens, in a format that other tools can read (OpenTelemetry). Nothing leaves the PC.

## Scope
- In: recording the steps, the page of a run (dashboard and Agents tab), an OTLP JSON file to save, made-up traces for `--dashboard --fake`.
- Out: sending traces to another program, a trace viewer of its own, traces in the terminal, comparing runs.

## Acceptance
- [x] Each model and tool call belongs to the agent and the turn that made it, tested over a whole question for email and news
- [x] No text of a user, a mail or a website in a trace, tested
- [x] Other libraries cannot add to our spans or see them, tested
- [x] Old traces are deleted with the other records
- [x] ruff, mypy, pytest green

## Completion report
- **Changed:** `core/tracing.py` (records), `core/traces.py` (tree, sums, file), `schemas/trace.py`, the table `spans`, the page of a run, the sample runs, and one or two lines
  where work starts: `agents/run.py`, `agents/news.py`, `llm/client.py`, `llm/embed.py`, `core/audit.py`, `core/github_update.py`, `connectors/news/client.py`.
- **Tested** with stub models and made-up data only, on Linux.
- **Open:** a trace with Bonsai on Om's PC, and opening the file in a viewer such as Jaeger.
