$ErrorActionPreference = "Stop"
$workspace = Split-Path -Parent $PSScriptRoot
$python = Join-Path $workspace "tools\python310\python.exe"
if (-not (Test-Path $python)) {
    $python = (Get-Command python -ErrorAction Stop).Source
}
$ffmpegBin = Join-Path $workspace "tools\ffmpeg\bin"
if (Test-Path $ffmpegBin) {
    $env:PATH = "$ffmpegBin;$env:PATH"
}
$analyzer = Join-Path $PSScriptRoot "analyze_reference_motion.py"
& $python $analyzer @args
exit $LASTEXITCODE
