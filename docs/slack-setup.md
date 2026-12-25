# Connect your Slack

The easier way: `uv run harness --home`, then **Profile**, then **Connect** next to Slack. This page is for the terminal.

One time, about 5 minutes. The harness gets nine permissions that only read. It cannot post, react, delete or change
anything. It reads what you can read as a member: your direct messages, and the channels that you have joined.

**Is it a workspace of your school or company?** Its administrators may have to approve the app, and their rules decide
whether you may read its messages with your own tool. Ask them first. In a workspace of your own, just go on.

## 1. Create your own Slack app
1. Open [Your Apps](https://api.slack.com/apps?new_app=1) and choose **From a manifest**.
2. Pick your workspace.
3. Choose **JSON**, replace what is there with this, and create the app:

```json
{
  "display_information": {
    "name": "local-harness",
    "description": "Reads my messages on my own PC. Cannot post."
  },
  "oauth_config": {
    "redirect_urls": ["http://localhost:21823"],
    "scopes": {
      "user": [
        "channels:history",
        "channels:read",
        "groups:history",
        "groups:read",
        "im:history",
        "im:read",
        "mpim:history",
        "mpim:read",
        "users:read"
      ]
    },
    "pkce_enabled": true
  },
  "settings": {
    "org_deploy_enabled": false,
    "socket_mode_enabled": false,
    "token_rotation_enabled": false
  }
}
```

4. On the page **Basic Information**, copy the **Client ID**. It looks like `1234567890.1234567890`. You do not need the
   Client Secret or any token: leave them where they are, and never paste them into a chat.
5. Add this line to the file `.env` in the project folder, with your own number:

```
HARNESS_SLACK_CLIENT_ID=1234567890.1234567890
```

Do not turn on public distribution. Slack lets an app read much less once it is offered to other workspaces.

## 2. Sign in
```powershell
uv run harness --login slack
```
Your browser opens. Choose the workspace and allow the app. The terminal then names the workspace. The sign-in is saved in
Windows Credential Manager as `local-harness/slack`.

## 3. Ask
```powershell
uv run harness --check slack                            # counts only, no message text
uv run harness "Anything for me on Slack?"
uv run harness --fake "Anything for me on Slack?"       # made-up messages
```
Once Slack is connected, `uv run harness` without a question looks in your email and in Slack.

## Disconnect
`uv run harness --logout slack` deletes the sign-in from this computer and tells Slack to end it.

## What it does not see
- An answer in a thread, if the thread started before the days that were searched.
- Channels that you have not joined, archived channels, pictures and files. It only sees that a message has a file.
- More than 45 direct messages and channels per search. Direct messages come first, but at most 30 if there are many channels. The answer says how many were not read.

## If it does not work
| Message | What to do |
| --- | --- |
| Set HARNESS_SLACK_CLIENT_ID in .env | Step 1.5. Use the Client ID, not the App ID or a token |
| The browser says that an administrator must approve the app | Send the request, or use a workspace of your own |
| `bad_redirect_uri` or `pkce_not_allowed` | The app's settings differ from step 1.3. Paste them again under **App Manifest** |
| Another program uses port 21823 | Close it, or restart Windows, and sign in again |
| Slack did not grant exactly the reading permissions | Remove every other scope under **OAuth & Permissions**, and all Bot Token Scopes |
| `missing_scope` | Run `uv run harness --login slack` again |
| Not signed in, or the sign-in has ended | Run `uv run harness --login slack` again |
| Slack is busy | Slack allows about 50 requests of a kind per minute. Wait a minute |

Slack's own pages: [sign-in without a secret](https://docs.slack.dev/authentication/using-pkce),
[limits](https://docs.slack.dev/apis/web-api/rate-limits).
