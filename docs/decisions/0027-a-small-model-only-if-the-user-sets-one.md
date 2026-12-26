# 0027. A small model for easy work, off unless the user sets one

- Status: Accepted
- Date: 2026-12-26

## Context
Om asked for a smart choice of the model (task 038): a small, fast one for easy work and Bonsai 9B for the rest. On a card with 8 GB, a second model costs memory and time to load.

## Decision
- **Off by default.** Measured on Om's PC, it saves less than a second per question and costs seconds after each pause ([model-choice.md](../model-choice.md)).
- **`HARNESS_SMALL_MODEL` switches it on.** The kind of work decides, in one table in code (`harness.llm.model_choice`), and no model does. Asking a model how hard a question is would take
  as long as the planner itself.
- **Only agents that pick:** planner, meetings and headlines. They have no tools, and their answer is a topic or numbers that code checks. Agents that write about mail or that have a tool stay with the main
  model, because small models follow more hidden orders.
- **The main model takes over** if the small one gives no usable answer. After a failed call, such as for a model that is not installed, it does the rest of the run.

## Consequences
- With another graphics card, or a better small model, it is one setting and one eval (`evals/model_choice.py`) away.
- An agent joins the table only with a score at least as good as that of the main model.
- A wrong answer in the right form is not noticed, as with the main model.
- No option on the home page, because we would advise against it.
