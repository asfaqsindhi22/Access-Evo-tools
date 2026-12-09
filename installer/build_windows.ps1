# Builds build\app: a private Python with the app and its packages, plus Chromium.
# Run on Windows (the GitHub Actions workflow does this).
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$app = Join-Path $root "build\app"
if (Test-Path $app) { Remove-Item -Recurse -Force $app }
New-Item -ItemType Directory -Force $app | Out-Null

# python-build-standalone: a full, relocatable CPython 3.12 for Windows x64.
$pyUrl = "https://github.com/astral-sh/python-build-standalone/releases/download/20251217/cpython-3.12.12+20251217-x86_64-pc-windows-msvc-install_only.tar.gz"
$tgz = Join-Path $root "build\python.tar.gz"
Invoke-WebRequest -Uri $pyUrl -OutFile $tgz
tar -xzf $tgz -C $app          # unpacks to build\app\python
$py = Join-Path $app "python\python.exe"

& $py -m pip install --upgrade pip
& $py -m pip install --no-warn-script-location $root
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }

$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $app "browsers"
& $py -m playwright install chromium
if ($LASTEXITCODE -ne 0) { throw "playwright install failed" }

& $py -m lca --selftest
if ($LASTEXITCODE -ne 0) { throw "selftest failed" }
Write-Host "build\app ready"
