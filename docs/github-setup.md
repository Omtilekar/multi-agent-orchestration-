# Get GitHub updates every morning

To see GitHub on the home page, use `uv run harness --home`, then **Profile**, then **Connect** next to GitHub. This page is for the terminal and the
daily page.

One time, about 3 minutes. The harness gets a token that can only read. It cannot comment, merge, close or change anything.

## 1. Connect
```powershell
uv run harness --github-login
```
1. GitHub opens with the form for a new token. The name and the three permissions are filled in: Actions, Issues and Pull
   requests, all **Read-only**. GitHub adds Metadata by itself. Do not add others.
2. Under **Repository access**, choose **All repositories**. Else private repositories are missing.
3. Click **Generate token** and copy the token. GitHub shows it only once.
4. Paste it in the terminal and press Enter. It stays invisible.

Do not paste the token into a chat. It is saved in Windows Credential Manager as `local-harness/github`.

## 2. Try it
```powershell
uv run harness --github               # in the terminal
uv run harness --github-page          # as a page in the browser
uv run harness --fake --github-page   # made-up news, needs no token
```

## 3. Every morning
```powershell
uv run harness --github-daily 07:00
```
The page then opens in your browser every day at that time, if you are signed in to Windows. If the PC is off or asleep, the page opens soon after you are
back. It covers everything since the last page, up to a week. For another time, run the command again.
If you move the project folder, run it again too.

## What it shows
Pull requests that wait for your review, what is assigned to you, failed GitHub Actions, new and closed issues and pull requests, and other activity
in your repositories and in threads you take part in. Releases, and commits without a pull request, do not show.

## Stop
```powershell
uv run harness --github-daily off
uv run harness --github-logout
```
Then delete the token at [GitHub](https://github.com/settings/personal-access-tokens) as well.

## If it does not work
| Message | What to do |
| --- | --- |
| Not signed in to GitHub, or the token has ended | A token works for at most a year. Run `uv run harness --github-login` again |
| That is not a fine-grained token | Use the form that `--github-login` opens. Tokens that start with `ghp_` are refused |
| GitHub refused the request (HTTP 403) | A permission is missing. Open the token at GitHub and compare it with step 1 |
| The Windows Task Scheduler refused the change | A work or school PC may not allow scheduled tasks. Ask the administrator |

Private repositories of other people do not show, because GitHub does not let this kind of token read them.
