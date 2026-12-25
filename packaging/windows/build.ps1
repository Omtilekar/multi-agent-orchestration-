#Requires -Version 7.4
# Builds dist\My-day-setup.exe: the app with its own Python and all packages, so that nobody has to install
# uv, Python or git. Needs uv and Inno Setup 6. Runs in .github/workflows/installer.yml, or by hand from anywhere.
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$root = Resolve-Path "$PSScriptRoot\..\.."
Set-Location $root
$app = "$root\build\my-day"
if (Test-Path $app) { Remove-Item $app -Recurse -Force }
New-Item -ItemType Directory $app | Out-Null

# A Python that works from any folder.
uv python install 3.12 --managed-python
$python = uv python find 3.12 --managed-python --no-project
Copy-Item (Split-Path (Resolve-Path $python)) "$app\python" -Recurse
Get-ChildItem "$app\python\Lib" -Filter EXTERNALLY-MANAGED | Remove-Item
$python = "$app\python\python.exe"

# Exactly the versions in uv.lock, checked against their hashes.
uv export --locked --no-dev --no-emit-project --quiet --output-file build\requirements.txt
uv pip install --python $python --require-hashes --link-mode copy --compile-bytecode -r build\requirements.txt

# The code looks for its data two folders above `harness`, as in the repository.
New-Item -ItemType Directory "$app\src", "$app\tests" | Out-Null
Copy-Item src\harness "$app\src\harness" -Recurse
Get-ChildItem "$app\src" -Recurse -Directory -Filter __pycache__ | Remove-Item -Recurse -Force
Copy-Item tests\fixtures "$app\tests\fixtures" -Recurse  # the made-up data of --fake
Set-Content "$app\python\Lib\site-packages\my-day.pth" '..\..\..\src' -Encoding ascii
Copy-Item .env.example "$app\settings.env"
Copy-Item packaging\windows\my-day.ico $app
& $python -m compileall -q "$app\src"
& $python -I -c "import harness.cli, harness.start; print('The app can be imported')"

$iscc = (Get-Command iscc -ErrorAction SilentlyContinue).Source
if (-not $iscc) {
    $iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" |
        Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $iscc) { throw 'Inno Setup 6 is missing. Get it with: winget install JRSoftware.InnoSetup' }
$version = & $python -I -c "import harness; print(harness.__version__)"
& $iscc /Qp "/DVersion=$version" "/DApp=$app" "/O$root\dist" packaging\windows\my-day.iss
Get-Item "$root\dist\My-day-setup.exe" | Select-Object Name, @{ n = 'MB'; e = { [int]($_.Length / 1MB) } }
