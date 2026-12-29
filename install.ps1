<#
.SYNOPSIS
    Install or update Smart Micro-Break across Antigravity, Claude Code, Codex, Pi (派), and DSH on Windows.
.PARAMETER Target
    auto (default: Antigravity + every detected local host), all, or comma-separated subset: antigravity,claude,codex,pi,dsh
.PARAMETER Uninstall
    Cleanly remove Smart Micro-Break hooks, extensions, and skills for the selected targets without touching other hooks.
.EXAMPLE
    irm https://raw.githubusercontent.com/UnknownObject777/smart-microbreak/main/install.ps1 | iex
.EXAMPLE
    .\install.ps1 -Target all
.EXAMPLE
    .\install.ps1 -Target claude,codex,pi,dsh
#>
param(
    [string]$Target = 'auto',
    [switch]$Uninstall
)

$ErrorActionPreference = 'Stop'

$RepoUrl = 'https://github.com/UnknownObject777/smart-microbreak.git'
$SharedRoot = Join-Path $env:USERPROFILE '.smart-microbreak'
$RepoStage = Join-Path $SharedRoot 'repo'

function Resolve-PythonExe {
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    if ($env:CONDA_PREFIX -and (Test-Path (Join-Path $env:CONDA_PREFIX 'python.exe'))) {
        return (Join-Path $env:CONDA_PREFIX 'python.exe')
    }
    $envTxt = Join-Path $env:USERPROFILE '.conda\environments.txt'
    if (Test-Path $envTxt) {
        foreach ($line in (Get-Content $envTxt)) {
            $cand = Join-Path $line.Trim() 'python.exe'
            if ($line.Trim() -and (Test-Path $cand)) { return $cand }
        }
    }
    return $null
}

$LocalSource = if ($PSScriptRoot -and (Test-Path (Join-Path $PSScriptRoot 'scripts\install_adapters.py'))) { $PSScriptRoot } else { $null }

if (-not $LocalSource) {
    New-Item -ItemType Directory -Force -Path $SharedRoot | Out-Null
    if (Test-Path (Join-Path $RepoStage '.git')) {
        Write-Host "[Smart Micro-Break] Updating source cache in $RepoStage" -ForegroundColor Cyan
        git -C $RepoStage pull --ff-only
    } else {
        Write-Host "[Smart Micro-Break] Cloning from $RepoUrl to $RepoStage" -ForegroundColor Cyan
        git clone --depth 1 $RepoUrl $RepoStage
    }
    $LocalSource = $RepoStage
}

$Py = Resolve-PythonExe
if (-not $Py) {
    throw "Python 3.10+ not found. Please install Python 3.10+ and re-run install.ps1."
}

$installer = Join-Path $LocalSource 'scripts\install_adapters.py'
$pyArgs = @($installer, '--repo-root', $LocalSource, '--targets', $Target)
if ($Uninstall) { $pyArgs += '--uninstall' }

Write-Host "[Smart Micro-Break] Running multi-host installer (targets=$Target)..." -ForegroundColor Cyan
& $Py @pyArgs
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$cli = Join-Path $SharedRoot 'core\scripts\microbreak_cli.py'
if (-not $Uninstall -and (Test-Path $cli)) {
    Write-Host "`n[Smart Micro-Break] Restarting shared monitor daemon..." -ForegroundColor Green
    & $Py $cli daemon restart
    & $Py $cli status
    Write-Host "`nInstalled successfully! All selected AI hosts now share ~/.smart-microbreak/." -ForegroundColor Green
}
