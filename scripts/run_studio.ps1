$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $ProjectRoot "tools\python310\python.exe"
$Requirements = Join-Path $ProjectRoot "desktop\requirements-desktop.txt"
$EntryPoint = Join-Path $ProjectRoot "desktop\app\main.py"

if (!(Test-Path -LiteralPath $Python)) {
    throw "Python runtime not found: $Python"
}
if (!(Test-Path -LiteralPath $Requirements)) {
    throw "Desktop requirements file not found: $Requirements"
}
if (!(Test-Path -LiteralPath $EntryPoint)) {
    throw "Desktop application source not found: $EntryPoint"
}

Set-Location -LiteralPath $ProjectRoot
$env:PYTHONUTF8 = "1"

function Invoke-Python {
    param(
        [string[]]$Arguments,
        [switch]$SuppressStderr
    )

    # Windows PowerShell 5.1 may treat native stderr as a terminating error.
    # Temporarily use Continue and rely on Python's exit code instead.
    $PreviousPreference = $ErrorActionPreference
    $ErrorActionPreference = "Continue"

    if ($SuppressStderr) {
        & $Python @Arguments 2>$null
    }
    else {
        & $Python @Arguments
    }

    $ExitCode = $LASTEXITCODE
    $ErrorActionPreference = $PreviousPreference
    return $ExitCode
}

Write-Host "Checking desktop dependencies..." -ForegroundColor Cyan

$DependenciesReady = (Invoke-Python -Arguments @(
    "-c",
    "import PySide6.QtWidgets, PySide6.QtMultimediaWidgets"
) -SuppressStderr) -eq 0

if (!$DependenciesReady) {
    Write-Host "Installing desktop dependencies..." -ForegroundColor Yellow

    $InstallExitCode = Invoke-Python -Arguments @(
        "-m",
        "pip",
        "install",
        "-r",
        $Requirements
    )

    if ($InstallExitCode -ne 0) {
        throw "Installing desktop dependencies failed. Check the pip output above."
    }

    $DependenciesReady = (Invoke-Python -Arguments @(
        "-c",
        "import PySide6.QtWidgets, PySide6.QtMultimediaWidgets"
    ) -SuppressStderr) -eq 0

    if (!$DependenciesReady) {
        throw "PySide6 is still unavailable after installation. Check the Python environment."
    }
}

Write-Host "Starting Kaveh Video Studio..." -ForegroundColor Green
$RunExitCode = Invoke-Python -Arguments @($EntryPoint)

if ($RunExitCode -ne 0) {
    throw "Kaveh Video Studio exited with code $RunExitCode."
}
