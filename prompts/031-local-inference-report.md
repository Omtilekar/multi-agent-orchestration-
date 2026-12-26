# 031: Local inference report

Status: done
Branch: claude/project-thread-mmeuk0
Milestone: asked for by Om, outside the roadmap

## Goal
A page that shows, with numbers from Om's PC, how model size, compression and inference engine change speed, memory use and quality of the agents.

## Scope
- In: `bench/compare.py` (models, with the evals), `bench/engines.py` (engines), `bench/look.py`, `docs/local-inference.md`, the texts about the models that the app offers.
- Out: a change of the default model or engine, and prompts for other models.

## Acceptance
- [x] Speed, memory and quality of several sizes and compression levels, with made-up data only
- [x] The email models and the engines that Om asked for
- [x] ruff, mypy, pytest green

## Completion report
- **Changed:** see the scope. In four evals, an agent that gives no usable answer now counts as wrong instead of ending the run. No new packages.
- **Measured** on Om's PC (RTX 5060 laptop): 14 models once, `bonsai-2:9b` three times, 4 engines once.
- **Early commits** of this branch say task 029, which is another task.
- **Not done:** Ollama's setting for parallel requests, engines other than the four, PCs without a graphics card, real mail.
