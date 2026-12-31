$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $ProjectRoot "tools\python310\python.exe"
$InternalDir = Join-Path $ProjectRoot "Video-Studio\_internal"
$EntryPoint = Join-Path $ProjectRoot "desktop\app\main.py"

if (!(Test-Path -LiteralPath $Python)) {
    throw "Python runtime not found: $Python"
}
if (!(Test-Path -LiteralPath $EntryPoint)) {
    throw "Desktop application source not found: $EntryPoint"
}
if (!(Test-Path -LiteralPath (Join-Path $InternalDir "PySide6"))) {
    throw "Existing PySide6 folder not found: $(Join-Path $InternalDir 'PySide6')"
}

Set-Location -LiteralPath $ProjectRoot
$env:PYTHONUTF8 = "1"

# Reuse the locally stored PySide6 distribution. This folder is intentionally
# excluded from Git, so Git pulls will not replace or download these files.
if ([string]::IsNullOrWhiteSpace($env:PYTHONPATH)) {
    $env:PYTHONPATH = $InternalDir
}
else {
    $env:PYTHONPATH = $InternalDir + [IO.Path]::PathSeparator + $env:PYTHONPATH
}

function Invoke-Python {
    param(
        [string[]]$Arguments,
        [switch]$SuppressStderr
    )

    # Windows PowerShell 5.1 can treat native stderr as a terminating error.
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

Write-Host "Checking local desktop dependencies..." -ForegroundColor Cyan

$DependenciesReady = (Invoke-Python -Arguments @(
    "-c",
    "import PySide6.QtWidgets, PySide6.QtMultimediaWidgets; print(PySide6.__file__)"
)) -eq 0

if (!$DependenciesReady) {
    throw "The local PySide6 files exist but cannot be loaded by the project Python. No download was started. Check the PySide6 folder contents and Python compatibility."
}

Write-Host "Starting Kaveh Video Studio..." -ForegroundColor Green
$RunExitCode = Invoke-Python -Arguments @($EntryPoint)

if ($RunExitCode -ne 0) {
    throw "Kaveh Video Studio exited with code $RunExitCode."
}
