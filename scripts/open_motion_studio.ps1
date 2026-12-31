[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)]
    [ValidateSet("Remotion", "HyperFrames")]
    [string]$Engine
)
$ErrorActionPreference = "Stop"
$workspace = Split-Path -Parent $PSScriptRoot
$versionFile = Join-Path $workspace "tools\node\current.txt"
if (-not (Test-Path $versionFile)) { throw "Project Node.js is missing. Run scripts\install_video_toolchain.ps1." }
$version = (Get-Content $versionFile -Raw).Trim()
$nodeBin = Join-Path (Join-Path $workspace "tools\node") $version
$npmCmd = Join-Path $nodeBin "npm.cmd"
if (-not (Test-Path $npmCmd)) { throw "Project-local npm was not found." }
$env:PATH = "$nodeBin;$env:PATH"
$projectFfmpegBin = Join-Path $workspace "tools\ffmpeg\bin"
if (Test-Path $projectFfmpegBin -PathType Container) { $env:PATH = "$projectFfmpegBin;$env:PATH" }
$env:npm_config_cache = Join-Path $workspace "cache\npm"
$env:HYPERFRAMES_CACHE_DIR = Join-Path $workspace "cache\hyperframes"
$env:HYPERFRAMES_FONT_CACHE_DIR = Join-Path $env:HYPERFRAMES_CACHE_DIR "fonts"
$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $workspace "tools\browsers\remotion"

if ($Engine -eq "Remotion") {
    $project = Join-Path $workspace "motion\remotion"
    if (-not (Test-Path (Join-Path $project "package.json"))) { throw "Remotion project is missing. Run the installer." }
    Push-Location $project
    try {
        $cli = Join-Path $project "node_modules\.bin\remotion.cmd"
        $nodeExe = Join-Path $nodeBin "node.exe"
        if (-not (Test-Path $cli)) { throw "Remotion CLI is missing. Run the installer." }
        $browserExe = (& $nodeExe -e "const { chromium } = require('playwright'); process.stdout.write(chromium.executablePath());").Trim()
        if (-not (Test-Path $browserExe -PathType Leaf)) { throw "Project-local Remotion Chromium is missing. Run the installer." }
        $entryPoint = Join-Path $project "src\index.ts"
        if (-not (Test-Path $entryPoint -PathType Leaf)) { throw "Remotion entry point is missing: $entryPoint" }
        & $cli studio $entryPoint --browser-executable $browserExe
        if ($LASTEXITCODE -ne 0) { throw "Remotion Studio exited with code $LASTEXITCODE." }
    } finally { Pop-Location }
} else {
    $project = Join-Path $workspace "motion\hyperframes"
    $cli = Join-Path $project "node_modules\.bin\hyperframes.cmd"
    if (-not (Test-Path $cli)) { throw "HyperFrames is missing. Run the installer." }
    Push-Location $project
    try {
        & $cli preview
        if ($LASTEXITCODE -ne 0) { throw "HyperFrames preview exited with code $LASTEXITCODE." }
    } finally { Pop-Location }
}
