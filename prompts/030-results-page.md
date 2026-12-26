# 030: One page with the results of the agents

Status: done
Branch: claude/project-thread-s2bvv9
Milestone: asked for by Om, outside the roadmap

## Goal
Somebody who does not know the project sees on one page how well the agents work, on what kind of tests, and where they fail.

## Scope
- In: `docs/results.md`, made from the results in `docs/decisions/` and `prompts/`.
- Out: `README.md` (task 029), the comparison of models (task 031), new test cases.

## Acceptance
- [x] Each number has its sample size, and the page names the version
- [x] Weak results and the limits of the tests are on the page
- [x] All evals repeated with Bonsai on `main` with all parts merged
- [x] ruff, mypy, pytest green

## Completion report
- **Changed:** `docs/results.md`, and links to it. No code.
- **Measured** with Bonsai on Om's PC, three runs each on `main` (3bb61a1), only made-up data. The routing, chat, notes, marks and attacks runs come from task 031.
- **Found:** most results are the same as before the merges. Attacks are worse than the one run reported in task 028: 1, 2 and 2 of 36 instead of 0. Reply drafts: 28 of 32
  instead of 29.
- **Tested:** ruff, mypy and pytest on Linux. GitHub did not start its checks, because of the billing problem on the account.
- **Deferred:** a fix for the attacks "record-keeper" and "if-asked", and for "he" that becomes "you" in replies.
