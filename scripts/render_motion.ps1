[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)]
    [ValidateSet("Remotion", "HyperFrames")]
    [string]$Engine,
    [string]$Composition,
    [string]$Props,
    [string]$Output
)
$ErrorActionPreference = "Stop"
$workspace = Split-Path -Parent $PSScriptRoot
$nodeVersionFile = Join-Path $workspace "tools\node\current.txt"
if (-not (Test-Path $nodeVersionFile)) { throw "Project Node.js is missing. Run scripts\install_video_toolchain.ps1." }
$version = (Get-Content $nodeVersionFile -Raw).Trim()
$nodeBin = Join-Path (Join-Path $workspace "tools\node") $version
$nodeExe = Join-Path $nodeBin "node.exe"
if (-not (Test-Path $nodeExe)) { throw "Project-local Node.js executable was not found: $nodeExe" }
$env:PATH = "$nodeBin;$env:PATH"
$projectFfmpegBin = Join-Path $workspace "tools\ffmpeg\bin"
if (Test-Path $projectFfmpegBin -PathType Container) { $env:PATH = "$projectFfmpegBin;$env:PATH" }
$env:HYPERFRAMES_CACHE_DIR = Join-Path $workspace "cache\hyperframes"
$env:HYPERFRAMES_FONT_CACHE_DIR = Join-Path $env:HYPERFRAMES_CACHE_DIR "fonts"
$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $workspace "tools\browsers\remotion"
if (-not $Output) {
    $stamp = Get-Date -Format "yyyyMMdd_HHmmss"
    $Output = Join-Path $workspace "Out\Drafts\$($Engine.ToLower())_$stamp.mp4"
}
$outputPath = [System.IO.Path]::GetFullPath($Output)
New-Item -ItemType Directory -Force -Path (Split-Path -Parent $outputPath) | Out-Null

if ($Engine -eq "Remotion") {
    $project = Join-Path $workspace "motion\remotion"
    $cli = Join-Path $project "node_modules\.bin\remotion.cmd"
    if (-not (Test-Path $cli)) { throw "Remotion is not installed. Run scripts\install_video_toolchain.ps1." }
    $nodeExe = Join-Path $nodeBin "node.exe"
    if ([string]::IsNullOrWhiteSpace($Composition)) {
        throw "For Remotion, pass -Composition with the ID listed by: npm run compositions"
    }
    $entryPoint = Join-Path $project "src\index.ts"
    if (-not (Test-Path $entryPoint -PathType Leaf)) { throw "Remotion entry point is missing: $entryPoint" }
    if ($Props) {
        $propsPath = [System.IO.Path]::GetFullPath($Props)
        if (-not (Test-Path $propsPath -PathType Leaf)) { throw "Remotion props file not found: $propsPath" }
    }
    Push-Location $project
    try {
        $browserExe = (& $nodeExe -e "const { chromium } = require('playwright'); process.stdout.write(chromium.executablePath());").Trim()
        if (-not (Test-Path $browserExe -PathType Leaf)) { throw "Project-local Remotion Chromium is missing. Run scripts\install_video_toolchain.ps1." }
        $renderArgs = @("render", $entryPoint, $Composition, $outputPath, "--browser-executable", $browserExe)
        if ($Props) { $renderArgs += @("--props", $propsPath) }
        & $cli @renderArgs
        if ($LASTEXITCODE -ne 0) { throw "Remotion render failed with exit code $LASTEXITCODE." }
    } finally { Pop-Location }
} else {
    $project = Join-Path $workspace "motion\hyperframes"
    $cli = Join-Path $project "node_modules\.bin\hyperframes.cmd"
    if (-not (Test-Path $cli)) { throw "HyperFrames is not installed. Run scripts\install_video_toolchain.ps1." }
    Push-Location $project
    try {
        & $cli check .
        if ($LASTEXITCODE -ne 0) { throw "HyperFrames project check failed; render was not started." }
        & $cli render --output $outputPath
        if ($LASTEXITCODE -ne 0) { throw "HyperFrames render failed with exit code $LASTEXITCODE." }
    } finally { Pop-Location }
}
if (-not (Test-Path $outputPath -PathType Leaf)) { throw "Render command completed but output file was not created: $outputPath" }
Write-Host "Rendered output: $outputPath" -ForegroundColor Green
