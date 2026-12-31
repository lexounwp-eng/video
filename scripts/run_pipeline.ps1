$ErrorActionPreference = "Stop"

$workspace = Split-Path -Parent $PSScriptRoot
$python = Join-Path $workspace "tools\python310\python.exe"
$pipeline = Join-Path $PSScriptRoot "run_pipeline.py"
$ffmpegBin = Join-Path $workspace "tools\ffmpeg\bin"

if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw "Project Python runtime not found: $python"
}
if (-not (Test-Path -LiteralPath $pipeline -PathType Leaf)) {
    throw "Pipeline script not found: $pipeline"
}
if (-not (Test-Path -LiteralPath (Join-Path $ffmpegBin "ffmpeg.exe") -PathType Leaf) -or
    -not (Test-Path -LiteralPath (Join-Path $ffmpegBin "ffprobe.exe") -PathType Leaf)) {
    throw "Project FFmpeg/FFprobe are missing from: $ffmpegBin"
}

$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
$env:PATH = "$ffmpegBin;$env:PATH"
Set-Location -LiteralPath $workspace

Write-Host "Kaveh Video Editing pipeline" -ForegroundColor Cyan
Write-Host "Python: $python"
Write-Host "FFmpeg: $ffmpegBin"
& $python $pipeline @args
$exitCode = $LASTEXITCODE
if ($exitCode -ne 0) {
    Write-Host "Pipeline failed with exit code $exitCode." -ForegroundColor Red
} else {
    Write-Host "Pipeline completed successfully." -ForegroundColor Green
}
exit $exitCode
