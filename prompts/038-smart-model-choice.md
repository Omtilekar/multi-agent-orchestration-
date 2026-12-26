# 038: Smart model choice

Status: done
Branch: claude/project-thread-yv9eih (built on task 037)
Milestone: asked for by Om, outside the roadmap

## Goal
A small, fast model does the easy work and Bonsai the hard one, if that is faster without worse answers. Measure it, and say so if it does not help.

## Scope
- In: which agent may use a small model, the main model as fallback, a comparison with three small models on Om's PC.
- Out: an option on the home page, a model that judges how hard a question is, keeping both models loaded.

## Acceptance
- [x] Only agents that pick, without tools, can use the small model, tested
- [x] The main model takes over if the small one is missing or gives no usable answer, tested
- [x] Speed and right answers compared with Bonsai alone, also right after a pause
- [x] ruff, mypy, pytest green

## Completion report
- **Result:** no gain on Om's PC, so it is off. A question gets 0.5 to 0.8 s faster with the models loaded and 3 to 5 s slower after a pause (docs/model-choice.md).
- **Changed:** `llm/model_choice.py`, `Run.agent` and `Run.ask`, the setting `HARNESS_SMALL_MODEL`, `evals/model_choice.py` with new made-up cases in `evals/easy.json`, ADR 0027.
- **Tested:** all unit and e2e tests on Linux, and the eval twice with real models on Om's PC, with made-up data only.
- **Open:** Bonsai 9B lists all headlines if none fits a question. A better prompt may fix that without a second model.
