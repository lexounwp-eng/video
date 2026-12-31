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
if (!(Test-Path -LiteralPath (Join-Path $InternalDir "shiboken6"))) {
    throw "Existing shiboken6 folder not found: $(Join-Path $InternalDir 'shiboken6')"
}

Set-Location -LiteralPath $ProjectRoot
$env:PYTHONUTF8 = "1"
# Force Shiboken to use its embedded signature helpers; SBK_EMBED=0
# makes it probe a developer-only files.dir path that is absent here.
$env:SBK_EMBED = "1"

# PySide6 in _internal was collected by PyInstaller. Recreate the two
# PyInstaller runtime markers before importing it from the regular Python.
$InternalForPython = $InternalDir.Replace("\", "\\").Replace("'", "\'")
$Bootstrap = "import sys, os; sys._MEIPASS = r'$InternalForPython'; sys.frozen = True; sys.path.insert(0, sys._MEIPASS); _dll = os.add_dll_directory(sys._MEIPASS)"

function Invoke-Python {
    param(
        [string[]]$Arguments
    )

    # Windows PowerShell 5.1 can treat native stderr as a terminating error.
    $PreviousPreference = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & $Python @Arguments
    $ExitCode = $LASTEXITCODE
    $ErrorActionPreference = $PreviousPreference
    return $ExitCode
}

Write-Host "Checking bundled local PySide6..." -ForegroundColor Cyan

$CheckCode = $Bootstrap + "; import PySide6.QtWidgets, PySide6.QtMultimediaWidgets; print(PySide6.__file__)"
$CheckExitCode = Invoke-Python -Arguments @("-c", $CheckCode)

if ($CheckExitCode -ne 0) {
    throw "The bundled PySide6 could not be initialized. No download or installation was attempted."
}

Write-Host "Starting Kaveh Video Studio..." -ForegroundColor Green

$RunCode = $Bootstrap + "; import runpy; runpy.run_path(r'$($EntryPoint.Replace("\", "\\").Replace("'", "\'"))', run_name='__main__')"
$RunExitCode = Invoke-Python -Arguments @("-c", $RunCode)

if ($RunExitCode -ne 0) {
    throw "Kaveh Video Studio exited with code $RunExitCode."
}
