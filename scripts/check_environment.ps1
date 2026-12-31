$ErrorActionPreference = "Continue"
$missing = [System.Collections.Generic.List[string]]::new()

Write-Host "=== AI Video Editing environment check ===" -ForegroundColor Cyan

foreach ($command in @("python", "ffmpeg", "ffprobe", "git")) {
    $found = Get-Command $command -ErrorAction SilentlyContinue
    if ($found) {
        Write-Host ("{0}: {1}" -f $command, $found.Source) -ForegroundColor Green
    } else {
        Write-Host ("{0}: NOT FOUND" -f $command) -ForegroundColor Red
        $missing.Add($command)
    }
}

if (Get-Command python -ErrorAction SilentlyContinue) {
    Write-Host ""
    Write-Host "=== Python and Whisper ===" -ForegroundColor Cyan
    $pythonCheck = & python -c "import sys; print('Python ' + sys.version.split()[0]); raise SystemExit(0 if sys.version_info >= (3,10) else 1)" 2>&1
    $pythonExit = $LASTEXITCODE
    $pythonCheck | ForEach-Object { Write-Host $_ }
    if ($pythonExit -ne 0) {
        Write-Host "Python 3.10 or newer is required." -ForegroundColor Red
        $missing.Add("Python 3.10+")
    }

    $whisperCheck = & python -c "import whisper; print('Whisper module: available')" 2>&1
    if ($LASTEXITCODE -eq 0) {
        $whisperCheck | ForEach-Object { Write-Host $_ -ForegroundColor Green }
    } else {
        Write-Host "Whisper module: NOT FOUND (install openai-whisper)" -ForegroundColor Red
        $missing.Add("openai-whisper")
    }
}

if (Get-Command ffmpeg -ErrorAction SilentlyContinue) {
    Write-Host ""
    Write-Host "=== FFmpeg subtitle support ===" -ForegroundColor Cyan
    $filters = (& ffmpeg -hide_banner -filters 2>&1 | Out-String)
    if ($filters -match "(?m)^\s*[TSC\.]{3}\s+subtitles\s") {
        Write-Host "libass subtitles filter: available" -ForegroundColor Green
    } else {
        Write-Host "libass subtitles filter: NOT FOUND (a build with libass is required for burned-in captions)" -ForegroundColor Red
        $missing.Add("FFmpeg libass subtitles filter")
    }
}

Write-Host ""
Write-Host "=== Adobe application paths (optional) ===" -ForegroundColor Cyan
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
if ($missing.Count -gt 0) {
    Write-Host ("Environment check failed. Missing: " + ($missing -join ", ")) -ForegroundColor Red
    exit 1
}
Write-Host "Environment check passed. Adobe applications are optional for the Python pipeline." -ForegroundColor Green
