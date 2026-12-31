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
& $Python -c "import PySide6.QtWidgets, PySide6.QtMultimediaWidgets" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Installing desktop dependencies..." -ForegroundColor Yellow
    & $Python -m pip install -r $Requirements
    if ($LASTEXITCODE -ne 0) {
        throw "Installing desktop dependencies failed."
    }
}

Write-Host "Starting Kaveh Video Studio..." -ForegroundColor Green
& $Python $EntryPoint
if ($LASTEXITCODE -ne 0) {
    throw "Kaveh Video Studio exited with code $LASTEXITCODE."
}
