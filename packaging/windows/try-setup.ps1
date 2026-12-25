# Installs dist\My-day-setup.exe, opens the page with made-up data as the icon does, and uninstalls it.
# Only for CI: on your own PC it would replace and remove the app that you use.
$ErrorActionPreference = 'Stop'
if (-not $env:CI) { throw 'This runs in CI only' }
$root = Resolve-Path "$PSScriptRoot\..\.."
$app = "$env:LOCALAPPDATA\Programs\My day"
$run = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'

function Assert($what, $ok) {
    if (-not $ok) { throw "Failed: $what" }
    Write-Host "ok: $what"
}
function Wait-Until($what, $seconds, [scriptblock]$check) {
    $end = (Get-Date).AddSeconds($seconds)
    while (-not (& $check)) {
        if ((Get-Date) -gt $end) { throw "Failed after $seconds s: $what" }
        Start-Sleep -Milliseconds 500
    }
    Write-Host "ok: $what"
}
function Get-Processes { @(Get-Process pythonw -ErrorAction SilentlyContinue | Where-Object Path -Like "$app*") }

$setup = Start-Process "$root\dist\My-day-setup.exe" '/VERYSILENT', '/SUPPRESSMSGBOXES', '/TASKS=icon,login' -Wait -PassThru
Assert 'the setup ends without an error' ($setup.ExitCode -eq 0)
$icon = Join-Path ([Environment]::GetFolderPath('Desktop')) 'My day.lnk'
Assert 'there is an icon on the desktop' (Test-Path $icon)
Assert 'there is a settings file' (Test-Path "$app\.env")
$command = (Get-ItemProperty $run).'My day'
Assert 'it starts with Windows' ($command -like '*pythonw.exe" -I -m harness.start --at-login')
Push-Location $env:TEMP
$same = & "$app\python\python.exe" -I -c "from harness.core.windows_start import *; print(start_command()); print(starts_with_windows()); set_start_with_windows(False); print(starts_with_windows())"
Pop-Location
# Packages that the user installed for a Python of their own must not get into the app.
$others = "$env:APPDATA\Python\Python312\site-packages"
New-Item -ItemType Directory $others -Force | Out-Null
Set-Content "$others\pydantic.py" 'raise SystemExit("a module of another Python was loaded")'
Assert 'the app writes the same command as the setup' ($same[0] -eq $command)
Assert 'the app can switch it off' ($same[1] -eq 'True' -and $same[2] -eq 'False')

# Instead of a browser: a program that writes down the link.
$links = "$env:TEMP\links.txt"
Set-Content "$env:TEMP\browser.py" "import sys; open(r'$links', 'a').write(sys.argv[1] + '\n')" -Encoding utf8
$env:BROWSER = ("$app\python\python.exe" -replace '\\', '/' -replace '^(.*)$', '"$1"') + ' ' + ("$env:TEMP\browser.py" -replace '\\', '/') + ' %s'
$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($icon)
function Open-App { Start-Process $shortcut.TargetPath "$($shortcut.Arguments) --fake" -WorkingDirectory $shortcut.WorkingDirectory }
$clicked = Get-Date
Open-App
Wait-Until 'a click on the icon opens the page' 120 { (Test-Path $links) -and (Get-Content $links) }
Write-Host "    after $([int]((Get-Date) - $clicked).TotalSeconds) s"
$link = @(Get-Content $links)[0]
$page = Invoke-WebRequest $link -SessionVariable browser
Assert 'the page shows made-up data' ($page.Content -like '*Made-up data*')
$home_page = ([uri]$link).GetLeftPart('Authority') + '/'
Wait-Until 'mail, news, GitHub and Slack are there' 90 {
    $text = (Invoke-WebRequest $home_page -WebSession $browser).Content
    ($text -like '*Vendor contract*') -and ($text -notlike '*Getting the headlines*') -and
        ($text -notlike '*Asking GitHub*') -and ($text -notlike '*Reading Slack*')
}
Assert 'the news server works without a terminal' ((Invoke-WebRequest "${home_page}news" -WebSession $browser).Content -like '*Show summary*')

Open-App
Wait-Until 'a second click opens the page again' 30 { @(Get-Content $links).Count -eq 2 }
Assert 'with the same link' (@(Get-Content $links)[1] -eq $link)
Wait-Until 'the page offers to install the AI' 30 { (Invoke-WebRequest "${home_page}ai" -WebSession $browser).Content -like '*Install the AI*' }
Write-Host "    this PC: $(& "$app\python\python.exe" -I -c 'from harness.core.hardware import look_at_pc; print(look_at_pc())')"
$bye = Invoke-WebRequest "${home_page}quit" -Method Post -Body @{} -WebSession $browser
Assert 'the Quit button says goodbye' ($bye.Content -like '*My day is closed*')
Wait-Until 'and closes the app' 30 { (Get-Processes).Count -eq 0 }
Open-App
Wait-Until 'it opens with a new link' 60 { @(Get-Content $links).Count -eq 3 -and @(Get-Content $links)[2] -ne $link }
Start-Process "$app\python\pythonw.exe" '-I -m harness.start --quit --fake' -Wait
Wait-Until 'the setup can close it too' 30 { (Get-Processes).Count -eq 0 }

Set-Content "$app\data\keep.txt" 'mine'
Add-Content "$app\.env" '# mine'
Open-App
Wait-Until 'it opens again' 60 { @(Get-Content $links).Count -eq 4 }
$setup = Start-Process "$root\dist\My-day-setup.exe" '/VERYSILENT', '/SUPPRESSMSGBOXES' -Wait -PassThru
Assert 'an update works while the app is open' ($setup.ExitCode -eq 0)
Assert 'an update keeps the choice not to start with Windows' (-not (Get-ItemProperty $run).'My day')
Assert 'an update keeps data and settings' ((Test-Path "$app\data\keep.txt") -and ((Get-Content "$app\.env")[-1] -eq '# mine'))

$removed = Start-Process "$app\unins000.exe" '/VERYSILENT', '/SUPPRESSMSGBOXES' -Wait -PassThru
Wait-Until 'uninstalling removes the program and the icon' 60 { -not (Test-Path "$app\python") -and -not (Test-Path $icon) }
Assert 'it no longer starts with Windows' (-not (Get-ItemProperty $run).'My day')
Assert 'data is kept unless the user says otherwise' (Test-Path "$app\data\keep.txt")
