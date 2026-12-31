[CmdletBinding()]
param(
    [string]$AfterEffectsExe,
    [string]$Script
)

$ErrorActionPreference = "Stop"
$workspace = Split-Path -Parent $PSScriptRoot
$delivery = Join-Path $workspace "Out\Delivery"

if ([string]::IsNullOrWhiteSpace($Script)) {
    $candidate = Get-ChildItem -LiteralPath $delivery -Filter "*_after_effects_subtitles.jsx" -File -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending |
        Select-Object -First 1
    if (-not $candidate) {
        throw "No After Effects subtitle JSX found. Run scripts\run_pipeline.ps1 first."
    }
    $Script = $candidate.FullName
} else {
    $Script = [System.IO.Path]::GetFullPath($Script)
}

if (-not (Test-Path -LiteralPath $Script -PathType Leaf)) {
    throw "After Effects JSX not found: $Script"
}

if ([string]::IsNullOrWhiteSpace($AfterEffectsExe)) {
    $possible = @(
        "C:\Program Files\Adobe\Adobe After Effects 2025\Support Files\AfterFX.exe",
        "C:\Program Files\Adobe\Adobe After Effects 2026\Support Files\AfterFX.exe"
    )
    $AfterEffectsExe = $possible | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
}

if ([string]::IsNullOrWhiteSpace($AfterEffectsExe) -or
    -not (Test-Path -LiteralPath $AfterEffectsExe -PathType Leaf)) {
    throw "After Effects executable not found. Pass -AfterEffectsExe with the exact AfterFX.exe path."
}

Write-Host "Launching editable subtitle composition in After Effects..." -ForegroundColor Cyan
Write-Host "Script: $Script"
Start-Process -FilePath $AfterEffectsExe -ArgumentList @("-r", ('"{0}"' -f $Script)) -WorkingDirectory $workspace
