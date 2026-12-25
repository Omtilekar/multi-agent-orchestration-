# 0019. The user can add a meeting to their calendar

- Status: Accepted
- Date: 2026-12-25

## Context
Om wants Google Calendar on the home page, and an option to add a meeting that somebody suggests in a mail, with a reminder 10 minutes before (task 023). V1
was read-only everywhere. Text in a mail is untrusted, and small models get dates wrong. Google offers `calendar.events.owned`, which
can add, change and delete events, or `calendar.app.created`, which works only in a second calendar that the app makes.

## Decision
- **Main calendar, `calendar.events.owned`.** Om chose this over a second calendar and over read-only: a meeting should show the user as busy. The code
  allows listing, looking at and adding events, and refuses every other request.
- **Only the user adds.** No agent gets a tool for the calendar. The page shows a filled-in form, and a click on Add sends it.
- **Code finds the times, the model says which are meetings.** `harness.core.times` works out the day, the time and the time zone, and says what is
  uncertain. The model answers with numbers from that list. The title comes from the subject and the sender.
- **The reminder is Google's,** saved with the event. It works when the harness is closed, and on the phone.
- **A sign-in of its own.** Gmail keeps a token that can only read. The Google client is shared, so there is no second setup.
- The ID of the event is made from the email and the time, so the same meeting is not added twice, also after a restart. The audit log holds only that ID and when it was added.

## Consequences
- This is the first write access of the harness. A program that steals the token could change or delete events.
- Times in words that the code does not know are missed.
- Google ends all permissions of an app together, so it is told only when the last of Gmail and the calendar is signed out. Until then
  it still lists the access.
