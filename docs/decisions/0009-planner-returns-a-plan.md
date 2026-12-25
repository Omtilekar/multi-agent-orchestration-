# 0009. The planner returns a plan, and code runs it

- Status: Accepted
- Date: 2026-12-25

## Context
A question can be for the email agent, the news agent, both or neither. ADK can let a coordinator agent hand over to
sub-agents, or call them as tools. Then all agents share one conversation: email text would be in the context of the model that
decides what to ask the news agent, and an email could steer that. A small model also has to get a chain of tool calls
right, where one short answer is enough.

## Decision
- The planner is an agent without tools. It sees only the user's question, splits it into parts and gives each
  part a topic: inbox, AI news or other. Code turns the topics into steps, and `harness.agents.dispatch` runs them.
- "Other" is a topic of its own. In a first version the model listed the agents and left the list empty if none fitted.
  Bonsai got 11 of 20 tuning questions right with that: it often picked some agent, or none where one was needed.
- The agents never see each other's results. Code puts their answers side by side. No model merges them.
- If only one agent is needed, it gets the question exactly as the user wrote it, not as the model repeated it.
- A part with a word such as "they" or "it" is passed on together with the whole question, because the model does not fill in the name.
- If the planner gives no usable plan twice, the email agent gets the question, and the answer says so.
- `harness` without a question, and `--briefing`, skip the planner: they are always about email.
- Routing is measured by our own `evals/routing.py`, not `adk eval`: ADK's command loads all of `.env`, and it compares
  tool calls, which this planner does not make. The prompt is tuned on `routing_dev.json` only, so that the score on the 30
  questions of `routing.json` stays honest.

## Result
Measured on 2026-12-25 with `bonsai-2:9b`, one run: 27 of 30 (90%), which is exactly the target, and 20 of 20 on the
tuning questions. Median 0.8 s per question. Wrong: two questions about work that do not say they are about email ("Has Raj
finished the budget sheet?", "Tell Tom that Thursday at two is fine") went to nobody, and one question for both agents
went to email only. The prompt was not changed after this run.

## Consequences
- No email content can reach the news agent or a website, whatever an email says.
- A question where one agent needs what the other found, such as "is there news about the company Tom wrote about?", does
  not work.
- Each typed question costs one more short model call.
- Task 018 added Slack as a third agent. With Slack as a fourth topic in every prompt, Bonsai got worse at email and news: 24 of the
  30 questions right instead of 27, and 32 of 40 with the new ones. So code decides first: only a question with a word such as Slack,
  channel, thread or DM gets the prompt with Slack in it. All others get the prompt from before. A question that names Slack as a
  place ("by mail or on Slack?") always goes to the Slack agent too, if any agent gets it. The old Slack questions moved to the tuning
  set, and 11 new ones took their place. Measured on 2026-12-25, one run: 37 of 40 (92%), and 41 of 41 tuning questions.
- A new specialist needs a name in `Specialist`, a topic in the planner, a branch in `dispatch`, and new eval questions.
