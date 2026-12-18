#Requires -Version 5.1
<#
.SYNOPSIS
  Remove the extra command-line copy of handbuilt-cad that older installs added (decision 2026-12-18, one plugin channel).
.DESCRIPTION
  The plugin now arrives in one way only: claude.ai sync, which reaches chat, Cowork and every Claude Code session
  signed in to that account. Older installs also ran `claude plugin install handbuilt-cad@handbuilt-cad-plugins`,
  and that command-line copy outranked the synced one. setup.ps1 (part "cleanup") calls this script.

  For each Claude config folder on this PC (~\.claude, each ~\.claude-* folder, and CLAUDE_CONFIG_DIR):
  - Only when that config already has the synced copy (plugins\synced\<account>\manifest.json lists
    handbuilt-cad). Otherwise the command-line copy is kept and a WARN says to add the plugin on claude.ai for
    that account and start Claude Code once, so no session is ever left without the plugin.
  - Uninstalls the user-scope copy: claude plugin uninstall handbuilt-cad@handbuilt-cad-plugins --scope user.
  - Then removes the handbuilt-cad-plugins catalog from user scope, if no other plugin from it is still installed.
  - Project and local scope copies are only reported: removing them edits that project's own settings file, so
    that is a choice for that project (uninstall there with --scope project).
  Never touches another plugin or catalog. A missing claude CLI skips everything (exit 0).
  Then the same cleanup inside WSL: WSL keeps its own Claude Code config folders with their own copies, so
  retire-cli-copy.py runs there (wsl.exe, default distro, python3). Its lines start with "WSL ". -NoWsl skips it.
.PARAMETER NoWsl
  Leave the WSL config folders alone.
.PARAMETER WhatIf
  Print what would be removed and change nothing.
.PARAMETER UserHome
  Testing only. Home folder to look in instead of %USERPROFILE%.
.NOTES
  Output: one line per item, starting with DONE, WOULD, OK, SKIP or WARN. Exit code 0 unless the script itself failed.
#>
[CmdletBinding()]
param(
  [switch]$WhatIf,
  [string]$UserHome,
  [switch]$NoWsl
)

$ErrorActionPreference = 'Stop'
$TestHome = $PSBoundParameters.ContainsKey('UserHome')
$Plugin = 'handbuilt-cad'
$Catalog = 'handbuilt-cad-plugins'
$Key = "$Plugin@$Catalog"

if (-not $UserHome) { $UserHome = $env:USERPROFILE; if (-not $UserHome) { $UserHome = $HOME } }

function Read-Json([string]$Path) {
  try { if (Test-Path -LiteralPath $Path) { return (Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json) } } catch { }
  return $null
}

$configs = New-Object System.Collections.Generic.List[string]
$cands = @()
if ($env:CLAUDE_CONFIG_DIR -and -not $PSBoundParameters.ContainsKey('UserHome')) { $cands += $env:CLAUDE_CONFIG_DIR }
$cands += (Join-Path $UserHome '.claude')
$cands += @(Get-ChildItem -LiteralPath $UserHome -Directory -Force -Filter '.claude-*' -ErrorAction SilentlyContinue | ForEach-Object FullName)
foreach ($c in $cands) {
  if (-not (Test-Path -LiteralPath (Join-Path $c 'plugins\installed_plugins.json'))) { continue }
  $full = [IO.Path]::GetFullPath($c).TrimEnd('\', '/')
  if (-not ($configs | Where-Object { $_ -ieq $full })) { $configs.Add($full) }
}
function Invoke-WslCleanup {
  # WSL has its own Claude Code configs (~/.claude, ~/.claude-*); retire-cli-copy.py does the same cleanup there.
  if ($NoWsl -or $TestHome) { return }
  if (-not $IsWindows -and $PSVersionTable.PSEdition -eq 'Core') { return }
  $wsl = Get-Command wsl.exe -ErrorAction SilentlyContinue | Select-Object -First 1
  if (-not $wsl) { return }
  $py = Join-Path $PSScriptRoot 'retire-cli-copy.py'
  if (-not (Test-Path -LiteralPath $py)) { return }
  $ErrorActionPreference = 'Continue'
  $distros = @(& $wsl.Source -l -q 2>$null | ForEach-Object { ("$_" -replace "`0", '').Trim() } | Where-Object { $_ })
  $ErrorActionPreference = 'Stop'
  if (-not $distros.Count) { return }
  $full = [IO.Path]::GetFullPath($py)
  $lin = '/mnt/' + $full.Substring(0, 1).ToLowerInvariant() + ($full.Substring(2) -replace '\\', '/')
  $wslArgs = @('--', 'python3', $lin)
  if ($WhatIf) { $wslArgs += '--dry-run' }
  $ErrorActionPreference = 'Continue'
  try {
    $out = @(& $wsl.Source @wslArgs 2>&1 | ForEach-Object { "$_" } | Where-Object { $_.Trim() })
    $code = $LASTEXITCODE
  } catch { $out = @("$($_.Exception.Message)"); $code = 1 }
  $ErrorActionPreference = 'Stop'
  if ($code) { Write-Output ("WARN WSL cleanup did not run (exit $code): " + (($out | Select-Object -Last 2) -join ' ')); return }
  foreach ($l in $out) { if ($l -match '^(DONE|WOULD|OK|SKIP|WARN) ') { $l -replace '^(\w+) ', '$1 WSL ' } }
}

if ($configs.Count -eq 0) { Write-Output "OK no command-line plugin copies on this PC"; Invoke-WslCleanup; exit 0 }

$claude = Get-Command claude -ErrorAction SilentlyContinue | Select-Object -First 1

function Invoke-Claude([string]$Config, [string[]]$ArgList) {
  $old = $env:CLAUDE_CONFIG_DIR
  $env:CLAUDE_CONFIG_DIR = $Config
  $ErrorActionPreference = 'Continue'
  try {
    $out = @(& $claude.Source @ArgList 2>&1 | ForEach-Object { "$_" })
    return [pscustomobject]@{ Code = $LASTEXITCODE; Text = (($out -join ' ') -replace '\s+', ' ').Trim() }
  } finally {
    $ErrorActionPreference = 'Stop'
    if ($null -eq $old) { Remove-Item Env:\CLAUDE_CONFIG_DIR -ErrorAction SilentlyContinue } else { $env:CLAUDE_CONFIG_DIR = $old }
  }
}

foreach ($cfg in $configs) {
  $name = Split-Path $cfg -Leaf
  $installed = Read-Json (Join-Path $cfg 'plugins\installed_plugins.json')
  $rows = @()
  if ($installed -and $installed.plugins -and $installed.plugins.PSObject.Properties[$Key]) { $rows = @($installed.plugins.$Key) }
  if (-not $rows.Count) { Write-Output "OK $name has no command-line copy of $Plugin"; continue }

  $synced = $false
  foreach ($m in @(Get-ChildItem -LiteralPath (Join-Path $cfg 'plugins\synced') -Directory -ErrorAction SilentlyContinue)) {
    $man = Read-Json (Join-Path $m.FullName 'manifest.json')
    if ($man -and @($man.plugins | Where-Object { $_.name -eq $Plugin }).Count) { $synced = $true }
  }

  foreach ($r in @($rows | Where-Object { $_.scope -and $_.scope -ne 'user' })) {
    Write-Output ("SKIP $name keeps the $($r.scope)-scope copy for $($r.projectPath): removing it edits that project's settings. " +
      "If you want it gone: cd there, then claude plugin uninstall $Key --scope $($r.scope)")
  }
  if (-not @($rows | Where-Object { -not $_.scope -or $_.scope -eq 'user' }).Count) { continue }

  if (-not $synced) {
    Write-Output ("WARN $name kept its command-line copy: this account has no claude.ai copy of $Plugin yet. Add the plugin " +
      "at claude.ai (Customize, Plugins) for this account, start Claude Code once, then run setup again.")
    continue
  }
  if ($WhatIf) {
    Write-Output "WOULD $name`: claude plugin uninstall $Key --scope user (the claude.ai copy takes over)"
    Write-Output "WOULD $name`: claude plugin marketplace remove $Catalog --scope user (only if nothing else is installed from it)"
    continue
  }
  if (-not $claude) { Write-Output "SKIP $name`: the claude command is missing, so its command-line copy was left"; continue }

  $res = Invoke-Claude $cfg @('plugin', 'uninstall', $Key, '--scope', 'user')
  if ($res.Code) { Write-Output "WARN $name`: claude plugin uninstall $Key failed (exit $($res.Code)): $($res.Text)"; continue }
  Write-Output "DONE $name`: removed the command-line copy of $Plugin (the claude.ai copy takes over)"

  $after = Read-Json (Join-Path $cfg 'plugins\installed_plugins.json')
  $left = @()
  if ($after -and $after.plugins) { $left = @($after.plugins.PSObject.Properties | Where-Object { $_.Name -like "*@$Catalog" -and @($_.Value).Count }) }
  if ($left.Count) { Write-Output "SKIP $name keeps the $Catalog catalog: still used by $(@($left | ForEach-Object Name) -join ', ')"; continue }
  $res = Invoke-Claude $cfg @('plugin', 'marketplace', 'remove', $Catalog, '--scope', 'user')
  if ($res.Code) { Write-Output "WARN $name`: could not remove the $Catalog catalog (exit $($res.Code)): $($res.Text)" }
  else { Write-Output "DONE $name`: removed the $Catalog catalog" }
}
Invoke-WslCleanup
exit 0
