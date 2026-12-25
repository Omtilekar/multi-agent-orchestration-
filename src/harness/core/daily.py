"""Opens the GitHub update every day, through a task in the Windows Task Scheduler. The task only starts
the harness command."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from datetime import datetime, time, timedelta
from pathlib import Path

from harness.storage.database import PROJECT_ROOT

TASK_NAME = "local-harness GitHub update"
_ARGUMENTS = "-I -m harness.cli --github-page"

# The values come in through environment variables, so none of them can act as a command. StartBoundary is
# set by hand, because PowerShell adds the UTC offset of today, and the time would move with summer time.
_START = """
$ErrorActionPreference = 'Stop'
$action = New-ScheduledTaskAction -Execute $env:HARNESS_TASK_PROGRAM -Argument $env:HARNESS_TASK_ARGUMENTS `
    -WorkingDirectory $env:HARNESS_TASK_FOLDER
$trigger = New-ScheduledTaskTrigger -Daily -At '07:00'
$trigger.StartBoundary = $env:HARNESS_TASK_START
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 20)
Register-ScheduledTask -TaskName $env:HARNESS_TASK_NAME -Action $action -Trigger $trigger `
    -Settings $settings -Description 'Opens your GitHub update. Made by local-harness.' -Force | Out-Null
"""
_STOP = """
$ErrorActionPreference = 'Stop'
if (Get-ScheduledTask | Where-Object TaskName -eq $env:HARNESS_TASK_NAME) {
    Unregister-ScheduledTask -TaskName $env:HARNESS_TASK_NAME -Confirm:$false
}
"""


class DailyError(Exception):
    """The daily start could not be changed. The message is for the user."""


def next_start(text: str, now: datetime) -> datetime:
    """The next time that the clock shows `text`, in local time. Never in the past, because Windows could
    then start the task at once."""
    if not re.fullmatch(r"([01]?[0-9]|2[0-3]):[0-5][0-9]", text):
        raise DailyError("Give the time as hours and minutes, such as 07:00 or 18:30, or 'off'")
    hour, minute = map(int, text.split(":"))
    start = datetime.combine(now.date(), time(hour, minute))
    return start if start > now else start + timedelta(days=1)


def start_daily(start: datetime, name: str = TASK_NAME) -> None:
    """Replaces the task if there is one already."""
    # pythonw is Python without a terminal window, which would flash up every morning.
    program = Path(sys.executable).with_name("pythonw.exe")
    _powershell(
        _START,
        {
            "HARNESS_TASK_NAME": name,
            "HARNESS_TASK_PROGRAM": str(program if program.exists() else sys.executable),
            "HARNESS_TASK_ARGUMENTS": _ARGUMENTS,
            "HARNESS_TASK_FOLDER": str(PROJECT_ROOT),
            "HARNESS_TASK_START": f"{start:%Y-%m-%dT%H:%M:%S}",
        },
    )


def stop_daily(name: str = TASK_NAME) -> None:
    """Stopping what does not exist is fine."""
    _powershell(_STOP, {"HARNESS_TASK_NAME": name})


def _powershell(script: str, values: dict[str, str]) -> None:
    if sys.platform != "win32":
        raise DailyError("The daily update works on Windows only")
    system = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32"
    program = system / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    # PowerShell 7 puts folders in this variable whose modules the built-in PowerShell cannot load.
    env = {key: value for key, value in os.environ.items() if key.upper() != "PSMODULEPATH"}
    try:
        done = subprocess.run(  # noqa: S603  (a fixed program and script)
            [str(program), "-NoProfile", "-NonInteractive", "-Command", script],
            env={**env, **values},
            capture_output=True,
            timeout=90,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise DailyError(f"Windows PowerShell did not run ({type(error).__name__})") from None
    if done.returncode != 0:
        reason = " ".join(done.stderr.decode(errors="replace").split())[:300]
        raise DailyError(f"The Windows Task Scheduler refused the change: {reason}")
