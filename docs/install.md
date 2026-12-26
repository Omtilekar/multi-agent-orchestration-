# Install My day on your PC

For Windows 10 (22H2) or 11. You need no terminal, no Python and no administrator. Plan about 20 minutes, mostly waiting for downloads.

**Your PC:** 8 GB of memory at least. A graphics card with 6 GB or more of its own memory works best. Without one, summaries and replies take
much longer. Keep about 12 GB free on the drive.

## 1. Install
1. Open `My-day-setup.exe`.
2. Windows may say **Windows protected your PC**, because the file is not signed. Only go on if you got it from somebody you trust:
   click **More info**, then **Run anyway**.
3. Leave **Put an icon on the desktop** ticked. Tick **Open My day when Windows starts** if you want that.
4. Click **Install**, then **Finish**. After a few seconds the page opens in your browser.

## 2. Get the AI
My day needs two things to sum up mail and write replies: [Ollama](https://ollama.com), a free program that runs AI models on your own PC, and one model. If they
are missing, the first page says so. Click **Set it up**, choose a model, and click **Install the AI**. You can use the other pages meanwhile.

### Which model?
The page looks at the memory of your graphics card and of your PC, and marks the model that fits. All four are free.

| Model | Download | For |
| --- | --- | --- |
| Small, `bonsai-2:2b` | 0.9 GB | 8 GB of memory and no graphics card of its own |
| Light, `bonsai-2:4b` | 1.6 GB | 16 GB of memory, or a graphics card with 4 GB |
| **Standard**, `bonsai-2:9b` | 3.2 GB | A graphics card with 6 GB or more. My day was built and tested with this one |
| Large, `bonsai-2:27b` | 8.3 GB | A graphics card with 12 GB or more |

In [our tests](local-inference.md) with made-up mail, Standard was the best. Light came close, but fell for more tricks in mails. Small got a lot wrong, so use it only if nothing else
fits. Large is slower and sorted mail worse than Standard.
To see what your PC has: press **Ctrl+Shift+Esc**, then **Performance**. **GPU** shows "Dedicated GPU memory", and **Memory** shows the memory of the PC.

To change the model later, open **Profile, This app, Manage the AI**, then **Use another model**. The old one stays on the drive. To delete it, open the
Windows Terminal and type `ollama rm` and its name, such as `ollama rm bonsai-2:4b`.

### Install Ollama yourself
Only if the button does not work, or if you prefer it:
1. Open [Ollama's page for Windows](https://ollama.com/download/windows) and click **Download for Windows**.
2. Open `OllamaSetup.exe` and click **Install**. It needs no administrator.
3. Close its window. You need no account there: My day never uses Ollama's cloud models.
4. Go back to My day and load the page again. It now offers the model.

## 3. Connect your accounts
Open **Profile** and choose an app. Each one shows its steps, and can be left out. Start with Gmail: Google Calendar
uses the same setup, and then needs only one more switch and a sign-in.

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
| The Ollama on this PC is too old | Install the new one over it, as above |
| Answers are very slow | Choose a smaller model. Close games and other programs that use the graphics card |
| The model could not be downloaded | Check the internet and the free space, and click again. It goes on where it stopped |
| Nothing happens after a click on the icon | The first start can take half a minute. After that, restart the PC |
| A school or work PC blocks the setup | Its administrator decides that. Use a PC of your own |

For the person who makes the setup file: [development.md](development.md#the-setup-file-for-windows).
