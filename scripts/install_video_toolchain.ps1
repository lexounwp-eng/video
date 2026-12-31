[CmdletBinding()]
param(
    [switch]$SkipRemotion,
    [switch]$SkipHyperFrames,
    [switch]$SkipYtDlp,
    [switch]$ForceNodeRefresh
)
$ErrorActionPreference = "Stop"
$workspace = Split-Path -Parent $PSScriptRoot
$tools = Join-Path $workspace "tools"
$cache = Join-Path $workspace "cache"
$downloadCache = Join-Path $cache "downloads"
$nodeRoot = Join-Path $tools "node"
$nodeVersionFile = Join-Path $nodeRoot "current.txt"
$motionRoot = Join-Path $workspace "motion"
$remotionRoot = Join-Path $motionRoot "remotion"
$hyperframesRoot = Join-Path $motionRoot "hyperframes"
$ytDlpRoot = Join-Path $tools "yt-dlp"
$browserRoot = Join-Path $tools "browsers"
$remotionBrowserRoot = Join-Path $browserRoot "remotion"
$hyperframesCacheRoot = Join-Path $cache "hyperframes"
$workspaceFolders = @("raw", "reference", "خام", "رفرنس", "Out", "Out\Analysis", "Out\Drafts", "Out\Delivery")
New-Item -ItemType Directory -Force -Path $tools,$cache,$downloadCache,$motionRoot,$ytDlpRoot,$browserRoot,$remotionBrowserRoot,$hyperframesCacheRoot | Out-Null
$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $browserRoot "playwright"
$env:HYPERFRAMES_CACHE_DIR = $hyperframesCacheRoot
$env:HYPERFRAMES_FONT_CACHE_DIR = Join-Path $hyperframesCacheRoot "fonts"
New-Item -ItemType Directory -Force -Path $env:PLAYWRIGHT_BROWSERS_PATH,$env:HYPERFRAMES_FONT_CACHE_DIR | Out-Null
foreach ($folder in $workspaceFolders) {
    New-Item -ItemType Directory -Force -Path (Join-Path $workspace $folder) | Out-Null
}
$env:npm_config_cache = Join-Path $cache "npm"
New-Item -ItemType Directory -Force -Path $env:npm_config_cache | Out-Null
Write-Host "=== AI Video Editing local toolchain ===" -ForegroundColor Cyan
Write-Host "Workspace: $workspace"

# HyperFrames requires Node >=22.20. Install the official Windows x64 LTS ZIP locally.
$nodeExe = $null
if (-not $ForceNodeRefresh -and (Test-Path $nodeVersionFile)) {
    $recorded = (Get-Content $nodeVersionFile -Raw).Trim()
    $candidate = Join-Path (Join-Path $nodeRoot $recorded) "node.exe"
    if (Test-Path $candidate) { $nodeExe = $candidate }
}
if (-not $nodeExe) {
    Write-Host "[1/4] Downloading project-local Node.js LTS..." -ForegroundColor Cyan
    $index = Invoke-RestMethod -Uri "https://nodejs.org/dist/index.json"
    $release = $index | Where-Object {
        $_.lts -and ([version]$_.version.TrimStart("v") -ge [version]"22.20.0")
    } | Select-Object -First 1
    if (-not $release) { throw "No supported Node.js LTS release >=22.20.0 was found." }
    $version = $release.version
    $archiveName = "node-$version-win-x64.zip"
    $archivePath = Join-Path $downloadCache $archiveName
    $extractPath = Join-Path $downloadCache ("extract-" + $version)
    $installPath = Join-Path $nodeRoot $version
    if (-not (Test-Path $archivePath)) {
        Invoke-WebRequest -Uri "https://nodejs.org/dist/$version/$archiveName" -OutFile $archivePath
    }
    $nodeSumsPath = Join-Path $downloadCache "node-$version-SHASUMS256.txt"
    if (-not (Test-Path $nodeSumsPath)) {
        Invoke-WebRequest -Uri "https://nodejs.org/dist/$version/SHASUMS256.txt" -OutFile $nodeSumsPath
    }
    $nodeSumLine = Get-Content $nodeSumsPath | Where-Object { $_ -match "\s+$([regex]::Escape($archiveName))$" } | Select-Object -First 1
    if (-not $nodeSumLine) { throw "Official Node.js checksum entry was not found for $archiveName." }
    $expectedNodeHash = ($nodeSumLine -split "\s+")[0].ToLowerInvariant()
    $actualNodeHash = (Get-FileHash -LiteralPath $archivePath -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actualNodeHash -ne $expectedNodeHash) { throw "Node.js archive SHA-256 verification failed." }
    if (-not (Test-Path (Join-Path $installPath "node.exe"))) {
        if (Test-Path $extractPath) { Remove-Item $extractPath -Recurse -Force }
        New-Item -ItemType Directory -Force -Path $extractPath | Out-Null
        Expand-Archive -LiteralPath $archivePath -DestinationPath $extractPath -Force
        $extracted = Join-Path $extractPath "node-$version-win-x64"
        if (-not (Test-Path (Join-Path $extracted "node.exe"))) { throw "Unexpected Node.js archive layout." }
        New-Item -ItemType Directory -Force -Path $nodeRoot | Out-Null
        Move-Item -LiteralPath $extracted -Destination $installPath -Force
    }
    Set-Content -LiteralPath $nodeVersionFile -Value $version -Encoding ASCII
    $nodeExe = Join-Path $installPath "node.exe"
}
$nodeBin = Split-Path -Parent $nodeExe
$env:PATH = "$nodeBin;$env:PATH"

# Install the Python audio-enhancement runtime into the project-local interpreter.
$projectPython = Join-Path $tools "python310\python.exe"
if (Test-Path $projectPython -PathType Leaf) {
    Write-Host "Installing DeepFilterNet3 Python runtime into the project-local Python..." -ForegroundColor Cyan
    & $projectPython -m pip install deepfilternet soundfile
    if ($LASTEXITCODE -ne 0) { throw "DeepFilterNet3 Python dependencies could not be installed." }
    & $projectPython -c "from df.enhance import init_df; import soundfile; print('DeepFilterNet3 runtime: OK')"
    if ($LASTEXITCODE -ne 0) { throw "DeepFilterNet3 runtime verification failed." }
} else {
    Write-Warning "Project-local Python was not found at $projectPython; DeepFilterNet3 runtime installation was skipped."
}
$npmCmd = Join-Path $nodeBin "npm.cmd"
if (-not (Test-Path $npmCmd)) { throw "npm.cmd not found beside project-local Node.js." }
Write-Host "Node.js: $nodeExe" -ForegroundColor Green
& $nodeExe --version
& $npmCmd --version
if ($LASTEXITCODE -ne 0) { throw "Project-local npm could not start." }

if (-not $SkipYtDlp) {
    Write-Host "[2/4] Installing yt-dlp..." -ForegroundColor Cyan
    $ytDlpExe = Join-Path $ytDlpRoot "yt-dlp.exe"
    if (-not (Test-Path $ytDlpExe)) {
        Invoke-WebRequest -Uri "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe" -OutFile $ytDlpExe
    }
    $ytDlpSums = Join-Path $downloadCache "yt-dlp-SHA2-256SUMS"
    Invoke-WebRequest -Uri "https://github.com/yt-dlp/yt-dlp/releases/latest/download/SHA2-256SUMS" -OutFile $ytDlpSums
    $ytDlpSumLine = Get-Content $ytDlpSums | Where-Object { $_ -match "(?i)\s+\*?yt-dlp\.exe$" } | Select-Object -First 1
    if (-not $ytDlpSumLine) { throw "Official yt-dlp SHA-256 entry was not found." }
    $expectedYtDlpHash = ($ytDlpSumLine -split "\s+")[0].ToLowerInvariant()
    $actualYtDlpHash = (Get-FileHash -LiteralPath $ytDlpExe -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actualYtDlpHash -ne $expectedYtDlpHash) { throw "yt-dlp executable SHA-256 verification failed." }
    Write-Host "yt-dlp installed and SHA-256 verified: $ytDlpExe" -ForegroundColor Green
}
if (-not $SkipRemotion) {
    Write-Host "[3/4] Preparing Remotion..." -ForegroundColor Cyan
    if (-not (Test-Path (Join-Path $remotionRoot "package.json"))) {
        throw "The tracked Remotion starter project is missing. Restore motion\remotion from the repository before installing."
    }
    Push-Location $remotionRoot
    try {
        & $npmCmd install --no-package-lock
        if ($LASTEXITCODE -ne 0) { throw "Remotion npm install failed." }
    } finally { Pop-Location }
    Push-Location $remotionRoot
    try {
        & $npmCmd install --no-save --package-lock=false playwright
        if ($LASTEXITCODE -ne 0) { throw "Project-local Playwright installation failed." }
        $playwrightCli = Join-Path $remotionRoot "node_modules\.bin\playwright.cmd"
        $env:PLAYWRIGHT_BROWSERS_PATH = $remotionBrowserRoot
        & $playwrightCli install chromium
        if ($LASTEXITCODE -ne 0) { throw "Project-local Chromium installation failed." }
        $browserExe = (& (Join-Path $nodeBin "node.exe") -e "const { chromium } = require('playwright'); process.stdout.write(chromium.executablePath());").Trim()
        if (-not (Test-Path $browserExe -PathType Leaf)) { throw "Project-local Chromium executable was not found: $browserExe" }
        Write-Host "Remotion Chromium: $browserExe" -ForegroundColor Green
    } finally { Pop-Location }
}
if (-not $SkipHyperFrames) {
    Write-Host "[4/4] Preparing HyperFrames..." -ForegroundColor Cyan
    if (-not (Test-Path (Join-Path $hyperframesRoot "index.html"))) {
        New-Item -ItemType Directory -Force -Path $hyperframesRoot | Out-Null
        Push-Location $hyperframesRoot
        try {
            & $npmCmd exec --yes --package=hyperframes@latest -- hyperframes init . --non-interactive --skip-skills
            if ($LASTEXITCODE -ne 0) { throw "HyperFrames project scaffolding failed." }
        } finally { Pop-Location }
    }
    Push-Location $hyperframesRoot
    try {
        if (-not (Test-Path "package.json")) { & $npmCmd init -y }
        & $npmCmd install --save-dev hyperframes
        if ($LASTEXITCODE -ne 0) { throw "HyperFrames npm install failed." }
    } finally { Pop-Location }
    $hyperframesCli = Join-Path $hyperframesRoot "node_modules\.bin\hyperframes.cmd"
    & $hyperframesCli browser ensure
    if ($LASTEXITCODE -ne 0) { throw "HyperFrames browser provisioning failed." }
}
# Install project-scoped Agent Skills at the repository root so Codex discovers both toolchains
# when the workspace itself is opened. Copies are kept local and .agents/skills is git-ignored.
Write-Host "Installing Codex project skills..." -ForegroundColor Cyan
Push-Location $workspace
try {
    & $npmCmd exec --yes --package=skills@latest -- skills add remotion-dev/skills --agent codex --copy --yes --no-gitignore
    if ($LASTEXITCODE -ne 0) { throw "Remotion Codex skills installation failed." }
    & $npmCmd exec --yes --package=skills@latest -- skills add heygen-com/hyperframes --skill hyperframes --skill hyperframes-cli --skill media-use --skill hyperframes-registry --skill reverse-any-video --skill style-sampling --skill slideshow --agent codex --copy --yes --no-gitignore
    if ($LASTEXITCODE -ne 0) { throw "HyperFrames Codex skills installation failed." }
} finally { Pop-Location }

Write-Host "Toolchain setup finished. System Python/Node and original media were not modified." -ForegroundColor Green
