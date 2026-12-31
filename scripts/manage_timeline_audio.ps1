$ErrorActionPreference = "Stop"
$workspace = Split-Path -Parent $PSScriptRoot
$python = Join-Path $workspace "tools\python310\python.exe"
$script = Join-Path $PSScriptRoot "manage_timeline_audio.py"

if (-not (Test-Path -LiteralPath $python)) {
    throw "Project Python runtime not found: $python"
}
if (-not (Test-Path -LiteralPath $script)) {
    throw "Timeline audio manager not found: $script"
}

Set-Location -LiteralPath $workspace
& $python $script @args
exit $LASTEXITCODE
