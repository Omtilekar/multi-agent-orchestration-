# 0020. Two modes in one app

- Status: Proposed
- Date: 2026-12-25

## Context
Om wants one version for people without technical knowledge, and one for technical people who can track the agents and have more options (task 024). The
dashboard already shows past runs, but as a separate command.

## Decision
- One app with a switch on the Profile page, not two apps: there is one thing to install, test and update. It starts in the simple mode.
- The technical mode adds an Agents tab. It shows the pages of the dashboard in the frame of the home page. `Shell` has the start of their addresses, so
  both places use the same code. `harness --dashboard` stays, because it also presents the project.
- The options of the technical mode count only while it is on. Otherwise a slow choice would stay in force where nobody can see it.
- The simple mode says what went wrong in plain words and what to do. The technical mode shows the error as the terminal does.

## Consequences
- The simple mode is not a protection: anyone who can open the page can switch.
- A new text on the home page is seen in both modes, so it needs plain words. A new error of a connector needs a line in `words.py` if its message is technical.
- The options do not change what the commands in the terminal use.
