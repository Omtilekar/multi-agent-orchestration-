# Send replies from the home page

One time, about 1 minute, after [Gmail](gmail-setup.md). Without this, you copy your replies into Gmail as before.

1. Run `uv run harness --home` or open the app. Go to **Profile**, then **Connect** next to Sending replies.
2. Sign in with the same account as for Gmail, and allow "Send email on your behalf".

Google may warn that it has not checked the app: it is your own, from the Gmail setup. This sign-in can only send. It cannot read, change or delete mail. It is saved in Windows Credential
Manager as `local-harness/gmail-send`.

## How it works
Open a mail, let the AI write a reply, and change it as you like. **Check and send** shows who gets it, the subject and the whole text. Nothing is sent before you click **Yes, send it**. After that it
cannot be taken back. No AI can click for you.

- Only the sender gets the reply: no copies and no attachments.
- Newsletters, adverts, no-reply addresses and suspicious mail have no such button.
- If the page says that the answer goes to another address than the one that the mail came from, send it only if you expect that address.

To try it without any real mail: `uv run harness --home --fake`.

## If it does not work
| Message | What to do |
| --- | --- |
| Not sent: the sign-in is missing or has ended | Connect Sending replies again in Profile |
| Not sent: Gmail does not find the conversation | You may have signed in with another account. Disconnect Sending replies and connect it with the one that you read |
| Nobody can say for certain whether the reply was sent | The connection broke in the middle. Look under Sent in Gmail before you send it again |

Disconnect it in Profile at any time. While Gmail or Google Calendar is connected, Google is not told, because it ends all permissions of your app together.
