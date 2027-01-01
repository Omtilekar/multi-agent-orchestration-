# 0026. Traces with OpenTelemetry, only on this PC

- Status: Accepted
- Date: 2026-12-26

## Context
Om wants to see each agent's steps, time and tokens for a question, in a common standard (task 037). The records so far do not say which agent called the model, or
what belongs to what. ADK and MCP can write OpenTelemetry spans themselves, but some of those hold prompts, tool results or answers.

## Decision
- **Our own spans.** `core/tracing.py` makes them with the OpenTelemetry SDK, for an agent, a turn (the agent is asked once), a model call, an embedding and a tool call.
  The names follow the conventions of OpenTelemetry for generative AI, such as `gen_ai.usage.input_tokens`. What they do not cover starts with `harness.`.
- **Apart from other libraries.** The tracer provider is never made the global one, and the current step is kept in a variable of our own. So ADK, MCP and LiteLLM
  can neither add spans nor write into ours.
- **No text.** A span holds names from our code, times, counts and the class of an error. Only attributes that we know by name are saved. Questions, tool arguments and
  results are never among them.
- **Kept in SQLite,** in the table `spans`, deleted like the other records. No exporter that uses the network. The user can save one trace as an OTLP JSON file, the format that
  tools such as Jaeger read.
- **The run ID is the trace ID.** The span around the whole run is made up when the trace is read, because a run can go on after a wait for the user.
- **No new download.** `opentelemetry-api` and `opentelemetry-sdk` were already installed for ADK. They are now named in `pyproject.toml`, because our code uses them.

## Consequences
- The page of a run shows the steps as a tree with bars, where the time went, and the sums of each agent. Runs from before have no trace.
- Model and tool calls are recorded twice: in the audit log and as a span. Each costs one more small write.
- A step is saved when it ends. While a run goes on, or after a crash, finished steps are shown without the open one above them.
- The conventions for generative AI are still changing, so names in the file may have to follow.
