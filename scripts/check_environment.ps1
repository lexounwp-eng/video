$ErrorActionPreference = "Continue"
$missing = [System.Collections.Generic.List[string]]::new()
$workspace = Split-Path -Parent $PSScriptRoot
$projectPython = Join-Path $workspace "tools\python310\python.exe"
$projectFfmpegBin = Join-Path $workspace "tools\ffmpeg\bin"
$projectFfmpeg = Join-Path $projectFfmpegBin "ffmpeg.exe"
$projectFfprobe = Join-Path $projectFfmpegBin "ffprobe.exe"
$projectNodeVersionFile = Join-Path $workspace "tools\node\current.txt"
$projectYtDlp = Join-Path $workspace "tools\yt-dlp\yt-dlp.exe"
$projectRemotionCli = Join-Path $workspace "motion\remotion\node_modules\.bin\remotion.cmd"
$projectHyperFramesCli = Join-Path $workspace "motion\hyperframes\node_modules\.bin\hyperframes.cmd"
$projectCodexSkills = Join-Path $workspace ".agents\skills"
$projectNode = $null
if (Test-Path $projectNodeVersionFile -PathType Leaf) {
    $nodeVersion = (Get-Content $projectNodeVersionFile -Raw).Trim()
    $candidateNode = Join-Path (Join-Path $workspace "tools\node\$nodeVersion") "node.exe"
    if (Test-Path $candidateNode -PathType Leaf) { $projectNode = $candidateNode }
}

function Get-PreferredCommandPath {
    param([string]$ProjectPath, [string]$CommandName)

    if ($ProjectPath -and (Test-Path $ProjectPath -PathType Leaf)) {
        return (Resolve-Path $ProjectPath).Path
    }

    $found = Get-Command $CommandName -ErrorAction SilentlyContinue
    if ($found) {
        return $found.Source
    }
    return $null
}

$pythonExe = Get-PreferredCommandPath -ProjectPath $projectPython -CommandName "python"
$ffmpegExe = Get-PreferredCommandPath -ProjectPath $projectFfmpeg -CommandName "ffmpeg"
$ffprobeExe = Get-PreferredCommandPath -ProjectPath $projectFfprobe -CommandName "ffprobe"
$gitExe = Get-PreferredCommandPath -ProjectPath $null -CommandName "git"
if ($projectNode) { $env:PATH = (Split-Path -Parent $projectNode) + [System.IO.Path]::PathSeparator + $env:PATH }

if (Test-Path $projectFfmpegBin -PathType Container) {
    $env:PATH = $projectFfmpegBin + [System.IO.Path]::PathSeparator + $env:PATH
}

Write-Host "=== AI Video Editing environment check ===" -ForegroundColor Cyan
foreach ($item in @(
    @{ Name = "python"; Path = $pythonExe },
    @{ Name = "ffmpeg"; Path = $ffmpegExe },
    @{ Name = "ffprobe"; Path = $ffprobeExe },
    @{ Name = "git"; Path = $gitExe }
)) {
    if ($item.Path) {
        Write-Host ("{0}: {1}" -f $item.Name, $item.Path) -ForegroundColor Green
    } else {
        Write-Host ("{0}: NOT FOUND" -f $item.Name) -ForegroundColor Red
        $missing.Add($item.Name)
    }
}

if ($pythonExe) {
    Write-Host ""
    Write-Host "=== Project Python and Whisper ===" -ForegroundColor Cyan
    $pythonCheck = & $pythonExe -c "import sys; print('Python executable: ' + sys.executable); print('Python ' + sys.version.split()[0]); raise SystemExit(0 if sys.version_info >= (3,10) else 1)" 2>&1
    $pythonExit = $LASTEXITCODE
    $pythonCheck | ForEach-Object { Write-Host $_ }
    if ($pythonExit -ne 0) {
        Write-Host "Python 3.10 or newer is required." -ForegroundColor Red
        $missing.Add("Python 3.10+")
    }

    $whisperCheck = & $pythonExe -c "import whisper; print('Whisper module: available')" 2>&1
    if ($LASTEXITCODE -eq 0) {
        $whisperCheck | ForEach-Object { Write-Host $_ -ForegroundColor Green }
    } else {
        Write-Host "Whisper module: NOT FOUND (install openai-whisper in the selected Python runtime)" -ForegroundColor Red
        $missing.Add("openai-whisper")
    }
}

if ($ffmpegExe) {
    Write-Host ""
    Write-Host "=== FFmpeg subtitle support ===" -ForegroundColor Cyan
    $filters = (& $ffmpegExe -hide_banner -filters 2>&1 | Out-String)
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
Write-Host "=== Optional motion and reference tools ===" -ForegroundColor Cyan
$optionalTools = @(
    @{ Name = "Project Node.js"; Path = $projectNode },
    @{ Name = "Project yt-dlp"; Path = $(if (Test-Path $projectYtDlp -PathType Leaf) { $projectYtDlp } else { $null }) },
    @{ Name = "Remotion CLI"; Path = $(if (Test-Path $projectRemotionCli -PathType Leaf) { $projectRemotionCli } else { $null }) },
    @{ Name = "HyperFrames CLI"; Path = $(if (Test-Path $projectHyperFramesCli -PathType Leaf) { $projectHyperFramesCli } else { $null }) },
    @{ Name = "Codex project skills"; Path = $(if (Test-Path $projectCodexSkills -PathType Container) { $projectCodexSkills } else { $null }) }
)
foreach ($item in $optionalTools) {
    if ($item.Path) {
        Write-Host ("{0}: {1}" -f $item.Name, $item.Path) -ForegroundColor Green
    } else {
        Write-Host ("{0}: NOT INSTALLED (run scripts\\install_video_toolchain.ps1)" -f $item.Name) -ForegroundColor Yellow
    }
}

Write-Host ""
if ($missing.Count -gt 0) {
    Write-Host ("Environment check failed. Missing: " + ($missing -join ", ")) -ForegroundColor Red
    exit 1
}
Write-Host "Environment check passed. Project-local runtimes are preferred; Adobe applications are optional." -ForegroundColor Green
