# Connect your Gmail

The easier way: `uv run harness --home`, then **Profile**, then **Connect** next to Gmail. This page is for the terminal.

One time, about 10 minutes. The harness gets one permission, `gmail.readonly`: it can read mail, and cannot send,
delete, label or change anything. It supports one account.

## 1. Create your own access at Google
1. Open [Google's personal setup page](https://console.cloud.google.com/auth/overview/personal), signed in with the
   Gmail account that the harness should read. Personal mode only ever lets in the account that created it, and
   you do not have to sign in again every 7 days.
2. Create a new project there, and choose **Desktop app** as the application type.
3. Click **Continue**, then **Download JSON**. Google shows this file only once.
4. Move the file into the `secrets/` folder of this project. Its name must start with `client_secret` and end with
   `.json`; rename it if needed.
5. [Switch on the Gmail API](https://console.cloud.google.com/apis/library/gmail.googleapis.com) for the same project.

Do not paste the file or its contents into a chat.

## 2. Sign in
```powershell
uv run harness --login
```
Your browser opens. Choose the same account and allow reading your email. The terminal then names the account.

The sign-in is saved in Windows Credential Manager as `local-harness/gmail`. You can now delete the
`client_secret` file, but you need it (or a new one) to sign in again.

## 3. Ask
```powershell
uv run harness --check                             # counts only, no email text
uv run harness "What needs my attention?"
uv run harness --fake "What needs my attention?"   # the made-up inbox
```

## Disconnect
`uv run harness --logout` deletes the sign-in from this computer and tells Google to end it. If Google Calendar or sending replies is connected too, Google is not told, because it
ends all permissions of your app together. Sign out of both, and the last one tells Google.

## If it does not work
| Message | What to do |
| --- | --- |
| Google sent an answer that the harness does not understand | Run `uv run harness --check`. Its output holds only counts and error codes, so you can share it |
| `accessNotConfigured` | The Gmail API is not switched on in this project: step 1.5. Wait a few minutes after that |
| `client_user_mismatch` in the browser | You chose another account than the one that created the project |
| The browser says an administrator blocks the app | A school or work account may not allow this. Use a private account, or ask the administrator |
| Not signed in, or the sign-in has ended | Run `uv run harness --login` again. Google ends a sign-in after a password change or 6 months without use |
| `invalid_client` | The client was deleted or its secret replaced at Google. Download a new file and sign in again |
| Expected one `client_secret*.json` file | Keep only the newest one in `secrets/` |

Google's own pages: [personal mode](https://support.google.com/cloud/answer/15544987),
[clients](https://support.google.com/cloud/answer/15549257).
