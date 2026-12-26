# 030: One page with the results of the agents

Status: in progress
Branch: claude/project-thread-s2bvv9
Milestone: asked for by Om, outside the roadmap

## Goal
Somebody who does not know the project sees on one page how well the agents work, on what kind of tests, and where they fail.

## Scope
- In: `docs/results.md`, made from the results in `docs/decisions/` and `prompts/`.
- Out: `README.md` (task 029), the comparison of models (task 031), new test cases.

## Acceptance
- [x] Each number has its sample size and the version that it was measured on
- [x] Weak results and the limits of the tests are on the page
- [ ] All evals repeated with Bonsai on `main` with all parts merged
- [ ] ruff, mypy, pytest green

## Completion report
