# 029: README and demo video

Status: in progress
Branch: claude/project-thread-og3wve
Milestone: asked for by Om, outside the roadmap

## Goal
Somebody who sees the project for the first time, such as a recruiter, understands within a minute what it does, how it is built and what was measured.

## Scope
- In: `README.md` with an architecture diagram, a demo video with made-up mail and answers of the real model, a check of the whole history for secrets and
  personal data, dead links to private pages.
- Out: making the repository public, the pages with test results (task 030) and the model comparison (task 031), which the README links.

## Acceptance
- [ ] Every link in the README leads somewhere, and the diagram is drawn by GitHub
- [ ] Every number in the README and the video was measured, and says that the data is made up
- [ ] The video shows only made-up data, and answers that the real model gave
- [ ] gitleaks finds nothing in the history
- [ ] ruff, mypy, pytest green

## Completion report
