# 026: The AI learns from corrections

Status: in progress
Branch: claude/project-thread-te9dha
Milestone: asked for by Om, outside the roadmap

## Goal
The user corrects the AI on the home page, and it does better the next time. Everything stays on the PC.

## Scope
- In: marking mails, rating summaries, learning from copied replies, `harness.agents.lessons`, `harness.agents.alike`, the table `feedback`, its card in Profile, `evals/feedback.py`.
- Out: retraining the model (tried separately first), feedback on news, the terminal commands.

## Acceptance
- [x] Corrections count at once, and are kept after a restart
- [x] They can be switched off and deleted, and never reach a log
- [x] ruff, mypy, pytest green
- [ ] Measured with Bonsai: better on corrected kinds of mail, no worse on others
