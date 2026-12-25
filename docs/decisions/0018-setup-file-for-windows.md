# 0018. One setup file for Windows, with its own Python

- Status: Proposed
- Date: 2026-12-25

## Context
Om wants people who are not technical to use the home page on their own PCs. Until now that took git, uv, a terminal and a settings file. The app has
about 440 MB of Python packages and needs Ollama with a model of several GB.

## Decision
- `packaging/windows` builds `My-day-setup.exe` with Inno Setup in CI. It holds a whole Python with the packages of `uv.lock`, and installs for one
  user, without an administrator. Nothing is downloaded or built on the user's PC during the setup.
- The installed folder has the same layout as the repository, so the code finds `data/` and `.env` in the same way. Updates never touch them.
- The icon starts `python -m harness.start` without a terminal. Two named Windows events make sure that there is one copy, and let a second click
  show the page again. The link with its key is not written to the disk for that.
- "Open when Windows starts" is a value in the registry of the user, not a scheduled task, because Windows shows it in its own settings.
- Ollama and the model are not in the file. The app installs Ollama with winget, which checks the download, and asks Ollama for the model.
- The page offers four sizes of `bonsai-2` and suggests one from the memory of the graphics card and the PC. One family, because the prompts were written and
  tested with its 9b model. It suggests 9b also for big cards, because 27b is slower and not tested here.
- Everyone makes their own access at Google and Slack (decided by Om on 2026-12-25). A shared Google app that reads Gmail is limited to 100
  people without Google's review, and [Slack slows shared apps](https://docs.slack.dev/changelog/2025/05/29/rate-limit-changes-for-non-marketplace-apps)
  to one request a minute.

## Consequences
- No new Python dependency. Inno Setup is needed only to build.
- The file is not signed, so Windows warns about it. Signing costs money and needs proof of identity, which only Om can decide.
- Without a terminal there is no Ctrl+C: the app ends through its page, `--quit`, or the end of the Windows session.
- The 2b and 4b models are offered without a test of our own. `evals/` should measure them.
- PCs without winget need Ollama from its website.
