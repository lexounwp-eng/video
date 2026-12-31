$ErrorActionPreference = "Stop"
$workspace = Split-Path -Parent $PSScriptRoot
$python = Join-Path $workspace "tools\python310\python.exe"
if (-not (Test-Path $python)) {
    throw "Project Python was not found: $python"
}
& $python -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $python -m pip install -r (Join-Path $PSScriptRoot "requirements-analysis.txt")
exit $LASTEXITCODE
