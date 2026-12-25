# Connect your Google Calendar

One time, about 3 minutes, after [Gmail](gmail-setup.md). The harness reads the events of your main calendar. It adds one only when you click
**Add to Google Calendar**, and it never changes or deletes any.

The easier way: `uv run harness --home`, then **Profile**, then **Connect** next to Google Calendar. This page is for the terminal.

1. [Switch on the Google Calendar API](https://console.cloud.google.com/apis/library/calendar-json.googleapis.com) in the same Google project
   that you made for Gmail.
2. Run `uv run harness --login calendar`. Your browser opens. Choose the same account and allow the permission.

Google's page says "See, create, change, and delete events on Google calendars you own". Google has no smaller permission for adding an event
to the main calendar. The harness itself has no code that changes or deletes one.

The sign-in is saved in Windows Credential Manager as `local-harness/calendar`, apart from the one for Gmail, which stays read-only. If you have not
connected Gmail, first do step 1 of [the Gmail setup](gmail-setup.md).

## Meetings from mail
If somebody writes "can we meet on Thursday at 2 pm", the Calendar card shows the meeting with **Add?**. Check the title, day and times, and click
**Add to Google Calendar**. Google reminds you 10 minutes before, on your phone too if the Google Calendar app may show notifications there.

## Test and disconnect
- `uv run harness --check calendar` shows only how many events there are, so you can share its output.
- `uv run harness --logout calendar` deletes the sign-in from this PC. Signing out of Gmail ends this one too, because Google ends all permissions
  of your app together. In turn, to end only the calendar at Google itself, you have to end both and connect Gmail again.

## If it does not work
| Message | What to do |
| --- | --- |
| `accessNotConfigured` | The Google Calendar API is not switched on in this project: step 1. Wait a few minutes after that |
| Google did not grant exactly the permission for your events | Sign in again and allow the box on Google's page |
| Not signed in, or the sign-in has ended | Run `uv run harness --login calendar` again |

For other messages, see [the Gmail setup](gmail-setup.md#if-it-does-not-work).
