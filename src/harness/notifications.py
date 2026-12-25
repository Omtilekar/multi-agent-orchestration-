"""Shows a pop-up of Windows. Its text stays in the notification centre of the PC until it is closed or an hour old."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

APP_ID = "LocalHarness.MyDay"
APP_NAME = "My day"

# The values come in through environment variables, so none of them can act as a command. The texts are set as
# text and not as XML, so a name in them cannot add a button or a picture.
_PREPARE = """
$ErrorActionPreference = 'Stop'
$key = "HKCU:\\Software\\Classes\\AppUserModelId\\$env:HARNESS_NOTICE_APP"
if (-not (Test-Path $key)) { New-Item -Path $key -Force | Out-Null }
New-ItemProperty -Path $key -Name DisplayName -Value $env:HARNESS_NOTICE_NAME -PropertyType String -Force | Out-Null
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom, ContentType = WindowsRuntime] | Out-Null
$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
$xml.LoadXml('<toast><visual><binding template="ToastGeneric"><text/><text/></binding></visual></toast>')
$texts = $xml.GetElementsByTagName('text')
$texts.Item(0).InnerText = $env:HARNESS_NOTICE_TITLE
$texts.Item(1).InnerText = $env:HARNESS_NOTICE_TEXT
if ($env:HARNESS_NOTICE_URL) {
    $xml.DocumentElement.SetAttribute('activationType', 'protocol')
    $xml.DocumentElement.SetAttribute('launch', $env:HARNESS_NOTICE_URL)
}
$notice = New-Object Windows.UI.Notifications.ToastNotification $xml
$notice.ExpirationTime = [DateTimeOffset]::Now.AddHours(1)
$notifier = [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($env:HARNESS_NOTICE_APP)
"""
_SHOW = "$notifier.Show($notice)\n"


class NotificationError(Exception):
    """The message is for the user."""


def can_notify() -> bool:
    return sys.platform == "win32"


def notify(title: str, text: str, url: str = "") -> None:
    """`url` opens on a click. Windows keeps it, so it must not hold a key."""
    _run(_PREPARE + _SHOW, title, text, url)


def _run(script: str, title: str, text: str, url: str) -> None:
    if sys.platform != "win32":
        raise NotificationError("Pop-ups work on Windows only")
    system = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32"
    program = system / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    # PowerShell 7 puts folders in this variable whose modules the built-in PowerShell cannot load.
    env = {key: value for key, value in os.environ.items() if key.upper() != "PSMODULEPATH"}
    values = {
        "HARNESS_NOTICE_APP": APP_ID,
        "HARNESS_NOTICE_NAME": APP_NAME,
        "HARNESS_NOTICE_TITLE": title,
        "HARNESS_NOTICE_TEXT": text,
        "HARNESS_NOTICE_URL": url,
    }
    try:
        done = subprocess.run(  # noqa: S603  (a fixed program and script)
            [str(program), "-NoProfile", "-NonInteractive", "-Command", script],
            env={**env, **values},
            capture_output=True,
            timeout=60,
            creationflags=subprocess.CREATE_NO_WINDOW,  # else a window flashes up
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise NotificationError(
            f"Windows PowerShell did not run ({type(error).__name__})"
        ) from None
    if done.returncode != 0:  # what it says could quote the text
        raise NotificationError("Windows did not show the pop-up")
