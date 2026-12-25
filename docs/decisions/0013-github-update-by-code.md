# 0013. The GitHub update is made by code

- Status: Proposed
- Date: 2026-12-25

## Context
Om wants GitHub updates early every morning. GitHub's answers are structured already: who asks for a review, what is
open, which check failed. A model could only reword or drop them, and Ollama may not be running at that hour. The harness had
nothing yet that starts by itself or shows something without a terminal.

GitHub's notification list works only with classic tokens, whose notification permission can also mark things as read.

## Decision
- Code reads, sorts and shows the update. No model and no agent takes part.
- The user makes a fine-grained token with three read permissions. It is kept in Windows Credential Manager. Other tokens are refused.
- Search and the list of workflow runs replace the notification list.
- The Windows Task Scheduler starts the harness once a day. The harness writes one local page and opens it.

## Consequences
- An update takes seconds, works without Ollama, and cannot be steered by text on GitHub.
- Nothing runs in the background between updates.
- The token has to be renewed after at most a year. The page says so when it has ended.
- A fine-grained token does not reach private repositories of other people.
- A question such as "what waits for me on GitHub?" needs a GitHub agent for the planner. It can use the same connector.
