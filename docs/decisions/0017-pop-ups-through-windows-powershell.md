# 0017. Pop-ups through Windows PowerShell

- Status: Proposed
- Date: 2026-12-25

## Context
Om wants pop-ups for new important mail and Slack messages, with quiet hours (task 021). Python has no way to show one, and the packages for it would be
a new dependency that needs Om's approval. Windows keeps the text of a pop-up in its notification centre, on the disk, and can show it on the
lock screen.

## Decision
- `harness.notifications` shows the pop-up with the PowerShell that is part of Windows. The texts come in through environment variables and are set as
  text, so a name in them can neither run a command nor add a button.
- A pop-up says how many are new and who they are from. Subjects, messages and summaries never go into it. It disappears after an hour.
- A click opens the home page by its address without the key, so the key is not kept by Windows. It works in the browser that has the page open.
- Code decides what is new (`harness.api.home.notices`): what the page showed at the start is not. In the quiet hours nothing is shown, and what came
  meanwhile is told once they are over.

## Consequences
- No new dependency. Each pop-up starts PowerShell, which takes a second or so in the background.
- One entry in the Windows registry of the user (`HKCU\Software\Classes\AppUserModelId\LocalHarness.MyDay`) holds the name that Windows shows.
- Pop-ups come only while the app is running, and at most as often as it updates.
