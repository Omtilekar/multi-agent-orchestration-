# Install My day on your PC

For Windows 10 (22H2) or 11. You need no terminal, no Python and no administrator. Plan about 20 minutes, mostly waiting for downloads.

**Your PC:** a graphics card with 8 GB of its own memory works well. Without one, the page works too, but summaries and replies take
much longer. Keep about 12 GB free on the drive.

## 1. Install
1. Open `My-day-setup.exe`.
2. Windows may say **Windows protected your PC**, because the file is not signed. Only go on if you got it from somebody you trust:
   click **More info**, then **Run anyway**.
3. Leave **Put an icon on the desktop** ticked. Tick **Open My day when Windows starts** if you want that.
4. Click **Install**, then **Finish**. After a few seconds the page opens in your browser.

## 2. Get the AI
The page says if the AI is missing, with a button that installs it. That is [Ollama](https://ollama.com), a free program that runs AI
models on your own PC, and one model of several GB. The page shows how far it is, and you can use the rest meanwhile.

## 3. Connect your accounts
Open **Profile** and choose an app. Each one shows its steps, and can be left out.

## Every day
- The icon opens the page. If it is open already, the icon just shows it again.
- Closing the browser tab does not stop the app. It goes on until you quit it or shut down the PC.
- **Profile, This app** has the choice to open it with Windows, and a button to quit it.

## Update
Open the newer `My-day-setup.exe`. Your sign-ins, settings and saved data stay.

## Uninstall
**Settings, Apps, Installed apps, My day, Uninstall** in Windows. It asks whether to delete your sign-ins and saved data as well. Ollama stays: remove
it in the same list. Its models are in the folder `.ollama` of your user.

## If it does not work
| What you see | What to do |
| --- | --- |
| This Windows cannot install it for you | Get Ollama from [its own page](https://ollama.com/download/windows), and click the button again |
| The model could not be downloaded | Check the internet and the free space, and click again. It goes on where it stopped |
| Nothing happens after a click on the icon | The first start can take half a minute. After that, restart the PC |
| A school or work PC blocks the setup | Its administrator decides that. Use a PC of your own |

For the person who makes the setup file: [development.md](development.md#the-setup-file-for-windows).
