<#
.SYNOPSIS
    Install or update the Smart Micro-Break plugin for Google Antigravity on Windows.
.EXAMPLE
    irm https://raw.githubusercontent.com/UnknownObject777/smart-microbreak/main/install.ps1 | iex
#>
$ErrorActionPreference = 'Stop'

$RepoUrl = 'https://github.com/UnknownObject777/smart-microbreak.git'
$PluginsRoot = Join-Path $env:USERPROFILE '.gemini\config\plugins'
$TargetDir = Join-Path $PluginsRoot 'smart-microbreak'

New-Item -ItemType Directory -Force -Path $PluginsRoot | Out-Null

$LocalSource = if ($PSScriptRoot -and (Test-Path (Join-Path $PSScriptRoot 'plugin.json'))) { $PSScriptRoot } else { $null }

if ($LocalSource -and ($LocalSource.TrimEnd('\') -ne $TargetDir.TrimEnd('\'))) {
    Write-Host "[Smart Micro-Break] Installing from local directory: $LocalSource" -ForegroundColor Cyan
    New-Item -ItemType Directory -Force -Path $TargetDir, "$TargetDir\assets", "$TargetDir\scripts", "$TargetDir\skills\smart-microbreak" | Out-Null
    Copy-Item (Join-Path $LocalSource 'plugin.json') $TargetDir -Force
    Copy-Item (Join-Path $LocalSource 'hooks.json') $TargetDir -Force
    Copy-Item (Join-Path $LocalSource 'README.md') $TargetDir -Force
    Copy-Item (Join-Path $LocalSource 'LICENSE') $TargetDir -Force -ErrorAction SilentlyContinue
    Copy-Item (Join-Path $LocalSource 'assets\logo.svg') (Join-Path $TargetDir 'assets') -Force
    Copy-Item (Join-Path $LocalSource 'skills\smart-microbreak\SKILL.md') (Join-Path $TargetDir 'skills\smart-microbreak') -Force
    Get-ChildItem (Join-Path $LocalSource 'scripts') -File | Where-Object { $_.Extension -in @('.py', '.cmd') } | ForEach-Object {
        Copy-Item $_.FullName (Join-Path $TargetDir 'scripts') -Force
    }
} elseif (Test-Path (Join-Path $TargetDir '.git')) {
    Write-Host "[Smart Micro-Break] Updating existing git installation in $TargetDir" -ForegroundColor Cyan
    git -C $TargetDir pull --ff-only
} elseif (-not (Test-Path $TargetDir)) {
    Write-Host "[Smart Micro-Break] Cloning from $RepoUrl to $TargetDir" -ForegroundColor Cyan
    git clone --depth 1 $RepoUrl $TargetDir
} else {
    Write-Host "[Smart Micro-Break] Plugin directory already exists at $TargetDir" -ForegroundColor Yellow
}

$Py = (Get-Command python -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source)
if (-not $Py -and (Test-Path "$env:USERPROFILE\.conda\environments.txt")) {
    foreach ($line in (Get-Content "$env:USERPROFILE\.conda\environments.txt")) {
        $cand = Join-Path $line.Trim() 'python.exe'
        if (Test-Path $cand) { $Py = $cand; break }
    }
}

if ($Py) {
    Write-Host "[Smart Micro-Break] Running self-check and starting monitor daemon..." -ForegroundColor Green
    & $Py (Join-Path $TargetDir 'scripts\microbreak_cli.py') daemon restart
    & $Py (Join-Path $TargetDir 'scripts\microbreak_cli.py') status
    Write-Host "`nInstalled successfully! Antigravity will auto-discover smart-microbreak on your next turn." -ForegroundColor Green
} else {
    Write-Warning "Python 3.10+ was not found automatically. Please install Python 3.10+ and run: python `"$TargetDir\scripts\microbreak_cli.py`" doctor"
}
