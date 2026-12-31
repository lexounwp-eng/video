$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $ProjectRoot "tools\python310\python.exe"
$Requirements = Join-Path $ProjectRoot "desktop\requirements-desktop.txt"
$EntryPoint = Join-Path $ProjectRoot "desktop\app\main.py"

if (!(Test-Path -LiteralPath $Python)) {
    throw "Python runtime not found: $Python"
}
if (!(Test-Path -LiteralPath $EntryPoint)) {
    throw "Desktop application source not found: $EntryPoint"
}

Set-Location -LiteralPath $ProjectRoot
$env:PYTHONUTF8 = "1"

Write-Host "Checking desktop dependencies..." -ForegroundColor Cyan

# PowerShell 5.1 can turn native stderr into terminating PowerShell errors.
# Run native commands through cmd.exe and rely on their exit codes instead.
$ImportCheck = '""' + $Python + '" -c "import PySide6.QtWidgets, PySide6.QtMultimediaWidgets" 2>nul"'
cmd.exe /d /c $ImportCheck
$DependenciesReady = ($LASTEXITCODE -eq 0)

if (!$DependenciesReady) {
    Write-Host "Installing desktop dependencies..." -ForegroundColor Yellow
    $InstallCommand = '""' + $Python + '" -m pip install -r "' + $Requirements + '""'
    cmd.exe /d /c $InstallCommand
    if ($LASTEXITCODE -ne 0) {
        throw "Installing desktop dependencies failed. Check the pip output above."
    }

    cmd.exe /d /c $ImportCheck
    if ($LASTEXITCODE -ne 0) {
        throw "PySide6 is still unavailable after installation. Check the Python environment."
    }
}

Write-Host "Starting Kaveh Video Studio..." -ForegroundColor Green
& $Python $EntryPoint
if ($LASTEXITCODE -ne 0) {
    throw "Kaveh Video Studio exited with code $LASTEXITCODE."
}
