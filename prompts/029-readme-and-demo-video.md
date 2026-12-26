# 029: README and demo video

Status: done
Branch: claude/project-thread-og3wve
Milestone: asked for by Om, outside the roadmap

## Goal
Somebody who sees the project for the first time, such as a recruiter, understands within a minute what it does, how it is built and what was measured.

## Scope
- In: `README.md` with an architecture diagram, a demo video with made-up mail and answers of the real model, a check of the whole history for secrets and
  personal data, dead links to private pages.
- Out: making the repository public, the pages with test results (task 030) and the model comparison (task 031), which the README links.

## Acceptance
- [ ] Every link in the README leads somewhere (two pages come with tasks 030 and 031), and the diagram is drawn by GitHub
- [x] Every number in the README and the video was measured, and says that the data is made up
- [x] The video shows only made-up data, and answers that the real model gave
- [x] gitleaks finds nothing in the history
- [x] ruff, mypy, pytest green

## Completion report
- **Changed:** `README.md`, `docs/images/home.png`, dead links to a private page in `ROADMAP.md`, `docs/architecture.md` and `docs/security.md`, and an example text on the Memory page.
- **Video:** 2:05 minutes, not in the repository because it is too large. The answers were recorded with `bonsai-2:9b` on Om's PC, on the made-up inbox, and played back to the
  app, which was then filmed. Its clock was set to a made-up morning. Waiting times are cut.
- **History:** gitleaks 8.21 over all 148 commits, which include the heads of all 31 pull requests: nothing found. No file from `secrets/`, `data/`, `logs/`, no `.env` and no
  database was ever committed.
- **Found on the way:** the example question of the old README, "What does the school want, and is there news about Quillmind?", was only half answered by the real model: the
  planner sorted the school part as "other". The README has another example now, and the gap is in `progress.md`.
- **Tested:** see the pull request. GitHub's checks did not run, because of the billing settings of the account.
- **Deferred:** making the repository public, a license, and a link to the video in the README. Those are for Om.
