[CmdletBinding()]
param(
    [Parameter(Mandatory=$true, Position=0)]
    [ValidateNotNullOrEmpty()]
    [string]$Url,
    [string]$OutputFolder
)
$ErrorActionPreference = "Stop"
$workspace = Split-Path -Parent $PSScriptRoot
$ytDlp = Join-Path $workspace "tools\yt-dlp\yt-dlp.exe"
$ffmpeg = Join-Path $workspace "tools\ffmpeg\bin"
if (-not $OutputFolder) {
    $OutputFolder = Join-Path $workspace "رفرنس"
    if (-not (Test-Path $OutputFolder)) { $OutputFolder = Join-Path $workspace "reference" }
}
if (-not (Test-Path $ytDlp -PathType Leaf)) {
    throw "yt-dlp is missing. Run scripts\install_video_toolchain.ps1 first."
}
New-Item -ItemType Directory -Force -Path $OutputFolder | Out-Null
$env:PATH = "$ffmpeg;$env:PATH"
$template = Join-Path $OutputFolder "%(title).180B [%(id)s].%(ext)s"
$downloadArgs = @(
    "--no-playlist","--windows-filenames",
    "--format","bv*+ba/b",
    "--merge-output-format","mp4",
    "--output",$template,
    "--no-overwrites",
    "--embed-metadata",
    $Url
)
Write-Host "Downloading reference into: $OutputFolder" -ForegroundColor Cyan
Write-Host "Only download media you are authorized to use." -ForegroundColor DarkGray
& $ytDlp @downloadArgs
if ($LASTEXITCODE -ne 0) { throw "yt-dlp failed with exit code $LASTEXITCODE." }
Write-Host "Reference download finished." -ForegroundColor Green
