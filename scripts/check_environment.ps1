$ErrorActionPreference = "Continue"

Write-Host "=== AI Video Editing environment check ===" -ForegroundColor Cyan

foreach ($command in @("python", "ffmpeg", "ffprobe", "git")) {
    $found = Get-Command $command -ErrorAction SilentlyContinue
    if ($found) {
        Write-Host ("{0}: {1}" -f $command, $found.Source) -ForegroundColor Green
    } else {
        Write-Host ("{0}: NOT FOUND" -f $command) -ForegroundColor Yellow
    }
}

Write-Host ""
Write-Host "=== Adobe application paths ===" -ForegroundColor Cyan

$adobePaths = @(
    "C:\Program Files\Adobe\Adobe Premiere Pro 2025",
    "C:\Program Files\Adobe\Adobe After Effects 2025"
)

foreach ($path in $adobePaths) {
    if (Test-Path $path) {
        Write-Host "Found: $path" -ForegroundColor Green
    } else {
        Write-Host "Not found: $path" -ForegroundColor Yellow
    }
}

Write-Host ""
Write-Host "Whisper CLI (optional):"
python -m whisper --help 2>$null | Select-Object -First 1
