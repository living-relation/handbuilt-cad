#Requires -Version 5.1
<#
.SYNOPSIS
  handbuilt-cad PC setup with no clone (decision 2026-12-18, no-clone setup): finds the newest handbuilt-cad on this
  PC and runs its setup.ps1.
.DESCRIPTION
  The "handbuilt-cad setup" desktop shortcut runs this file. It looks for the package in this order and runs
  setup.ps1 from the first one found, passing every parameter on:
    1. the claude.ai synced copy of handbuilt-cad in a Claude config folder (~\.claude, ~\.claude-*), newest first;
    2. a command-line (catalog) copy of handbuilt-cad, newest first;
    3. a fresh download of the main branch from GitHub (public repo, no sign-in), into a temp folder that is deleted
       afterwards;
    4. the package home itself (%LOCALAPPDATA%\handbuilt-cad\package), when offline.
  setup.ps1 copies the package into the package home and runs from there. Every part stays optional: setup.ps1 shows
  a menu when started here. On a PC that keeps a git clone of handbuilt-cad (a plugin developer's PC) it updates that
  clone (only a clean main, git pull --ff-only) and runs the clone's setup.ps1 instead, unless -UsePackageHome or
  -Download. It waits for a running CAD job or another CAD setup: exit 7 or 9 and nothing changed.

  First run on a new PC: ask Claude "set up this PC for CAD" (skill handbuilt-cad:cad-setup), or run the one line in
  INSTALL.md, which downloads this file and runs it.
.PARAMETER WhatIf
  Dry run: setup.ps1 -WhatIf (changes nothing).
.PARAMETER Pieces
  Passed to setup.ps1 (venv, models, freecad, wsl, sim, cursor, cleanup, or all; the Desktop shortcut is always made).
.PARAMETER Skip
  Passed to setup.ps1.
.PARAMETER UsePackageHome
  Passed to setup.ps1: move a clone PC to the package home.
.PARAMETER Download
  Skip the copies on this PC and use a fresh download of main.
.PARAMETER Where
  Only print which copy would be used, and exit.
#>
[CmdletBinding()]
param(
  [switch]$WhatIf,
  [string[]]$Pieces,
  [string[]]$Skip,
  [switch]$UsePackageHome,
  [switch]$Download,
  [switch]$Where
)

$ErrorActionPreference = 'Stop'
$Plugin = 'handbuilt-cad'
$ZipUrl = 'https://github.com/living-relation/handbuilt-cad/archive/refs/heads/main.zip'
$userHome = $env:USERPROFILE; if (-not $userHome) { $userHome = $HOME }
$local = $env:LOCALAPPDATA; if (-not $local) { $local = Join-Path $userHome 'AppData\Local' }
$pkgHome = Join-Path $local 'handbuilt-cad\package'

function Read-Json([string]$Path) {
  try { if (Test-Path -LiteralPath $Path) { return (Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json) } } catch { }
  return $null
}
function Test-Package([string]$Dir) {
  return ($Dir -and (Test-Path -LiteralPath (Join-Path $Dir 'setup.ps1')) -and (Test-Path -LiteralPath (Join-Path $Dir 'SETUP-ID')))
}

function Find-PluginCopy {
  $configs = @()
  if ($env:CLAUDE_CONFIG_DIR) { $configs += $env:CLAUDE_CONFIG_DIR }
  $configs += (Join-Path $userHome '.claude')
  $configs += @(Get-ChildItem -LiteralPath $userHome -Directory -Force -Filter '.claude-*' -ErrorAction SilentlyContinue | ForEach-Object FullName)
  $synced = @(); $cached = @()
  foreach ($cfg in $configs) {
    foreach ($acc in @(Get-ChildItem -LiteralPath (Join-Path $cfg 'plugins\synced') -Directory -ErrorAction SilentlyContinue)) {
      $man = Read-Json (Join-Path $acc.FullName 'manifest.json')
      foreach ($e in @($man.plugins | Where-Object { $_ -and $_.name -eq $Plugin })) {
        $dir = Join-Path $acc.FullName $Plugin
        if ($e.generation -and [int]$e.generation -gt 1) { $dir = Join-Path $acc.FullName ("$Plugin~g$($e.generation)") }
        if (Test-Package $dir) { $synced += [pscustomobject]@{ At = [string]$e.updatedAt; Dir = $dir; Kind = 'claude.ai synced copy' } }
      }
    }
    $inst = Read-Json (Join-Path $cfg 'plugins\installed_plugins.json')
    if ($inst -and $inst.plugins) {
      foreach ($p in @($inst.plugins.PSObject.Properties | Where-Object { $_.Name -like "$Plugin@*" })) {
        foreach ($r in @($p.Value | Where-Object { $_ -and (-not $_.scope -or $_.scope -eq 'user') -and $_.installPath })) {
          if (Test-Package ([string]$r.installPath)) { $cached += [pscustomobject]@{ At = [string]$r.lastUpdated; Dir = [string]$r.installPath; Kind = 'command-line copy' } }
        }
      }
    }
  }
  if ($synced.Count) { return ($synced | Sort-Object At | Select-Object -Last 1) }
  if ($cached.Count) { return ($cached | Sort-Object At | Select-Object -Last 1) }
  return $null
}

$fwd = @{}
if ($WhatIf) { $fwd.WhatIf = $true }
if ($Pieces) { $fwd.Pieces = $Pieces }
if ($Skip) { $fwd.Skip = $Skip }
if ($UsePackageHome) { $fwd.UsePackageHome = $true }

# A clone PC (the setup stamp names the clone): the clone is the toolkit there, so update and run it, not the plugin copy.
function Find-Clone {
  $st = Read-Json (Join-Path (Join-Path $local 'handbuilt-cad') 'setup-id.json')
  $dir = if ($st) { [string]$st.clone } else { '' }
  if ($dir -and (Test-Path -LiteralPath (Join-Path $dir '.git')) -and (Test-Package $dir)) { return $dir }
  return ''
}
# Update the clone only when that is safe; returns why not, or nothing when it is up to date.
function Update-Clone([string]$Dir) {
  if (-not (Get-Command git -ErrorAction SilentlyContinue)) { return 'git was not found' }
  $ErrorActionPreference = 'Continue'   # git writes normal progress to stderr; 5.1 would stop on it
  $branch = [string](& git -C $Dir rev-parse --abbrev-ref HEAD 2>$null)
  if ($branch -ne 'main') { return "it is on branch $branch, not main" }
  $changes = @(& git -C $Dir status --porcelain 2>$null).Count
  if ($changes) { return "it has $changes uncommitted change(s)" }
  & git -C $Dir pull --ff-only --quiet 2>$null | Out-Null
  if ($LASTEXITCODE) { return 'git pull --ff-only failed' }
  return ''
}
function Wait-Close {
  if (-not $WhatIf -and [Environment]::UserInteractive -and -not $env:CI) { try { if (-not [Console]::IsInputRedirected) { [void](Read-Host 'Press Enter to close') } } catch { } }
}

$src = $null
$clone = if ($UsePackageHome -or $Download) { '' } else { Find-Clone }
if ($clone) {
  if (-not $WhatIf -and -not $Where) {
    $check = Join-Path (Join-Path $PSScriptRoot 'scripts') 'cad-jobs.ps1'
    if (Test-Path -LiteralPath $check) {
      $jobs = @(& $check -Root $clone)
      $busy = $LASTEXITCODE
      if ($busy -eq 9) { Write-Host 'SKIPPED: another CAD setup is already running on this PC. Nothing changed; there is nothing to do here.'; Wait-Close; exit 9 }
      if ($busy) {
        foreach ($j in $jobs) { Write-Host $j }
        Write-Host 'WAIT: nothing changed: a CAD job uses the same toolkit (or could not be ruled out). Run this again when it has finished.' -ForegroundColor Yellow
        Wait-Close; exit 7
      }
    }
    $why = Update-Clone $clone
    if ($why) { Write-Host "This PC runs the CAD toolkit from the clone $clone, and it was left as it is: $why. Setup did not run." -ForegroundColor Yellow; Wait-Close; exit 5 }
  }
  $src = [pscustomobject]@{ At = ''; Dir = $clone; Kind = 'clone this PC runs from' }
}
if (-not $src -and -not $Download) { $src = Find-PluginCopy }
$tmp = $null
$code = 0
try {
  if (-not $src) {
    if ($Where) { Write-Output "would download $ZipUrl"; exit 0 }
    $tmp = Join-Path ([IO.Path]::GetTempPath()) ('hb-setup-' + [guid]::NewGuid().ToString('N'))
    try {
      New-Item -ItemType Directory -Path $tmp -Force | Out-Null
      Write-Host "No handbuilt-cad copy found on this PC. Downloading the newest from GitHub ..." -ForegroundColor White
      [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
      Invoke-WebRequest -Uri $ZipUrl -OutFile (Join-Path $tmp 'hb.zip') -UseBasicParsing
      Expand-Archive -LiteralPath (Join-Path $tmp 'hb.zip') -DestinationPath $tmp -Force
      $dir = @(Get-ChildItem -LiteralPath $tmp -Directory | Where-Object { Test-Package $_.FullName }) | Select-Object -First 1
      if ($dir) { $src = [pscustomobject]@{ At = ''; Dir = $dir.FullName; Kind = 'fresh download of main' } }
    } catch { Write-Host "Download failed: $($_.Exception.Message)" -ForegroundColor Yellow }
    if (-not $src -and (Test-Package $pkgHome)) { $src = [pscustomobject]@{ At = ''; Dir = $pkgHome; Kind = 'package home (offline: same version as last time)' } }
  }
  if (-not $src) { Write-Host 'No handbuilt-cad copy found and the download failed. Add handbuilt-cad on claude.ai, start Claude Code once, then try again.' -ForegroundColor Red; exit 1 }
  Write-Host "Using the $($src.Kind): $($src.Dir)" -ForegroundColor White
  if ($Where) { exit 0 }
  & (Join-Path $src.Dir 'setup.ps1') @fwd
  $code = $LASTEXITCODE
} finally {
  if ($tmp -and (Test-Path -LiteralPath $tmp)) { Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue }
}
Wait-Close
exit $code
