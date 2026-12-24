# handbuilt-cad setup for this PC. Safe to re-run. No clone needed (DECISIONS 2026-12-18 no-clone setup): run it from
# the handbuilt-cad plugin copy on this PC (the cad-setup skill or pc-setup.ps1 finds it), from a download, or from a
# clone. Run from anything that is not a git checkout, it copies the package into %LOCALAPPDATA%\handbuilt-cad\package
# (the package home: one fixed folder, so the WSL link and CAD_HOME never point at a folder that changes) and runs
# from there. A clone stays the toolkit folder (the way to change this repo).
#   powershell -NoProfile -ExecutionPolicy Bypass -File setup.ps1 [-WhatIf] [-Pieces a,b] [-Skip a,b] [-NoModels] [-NoVenv] [-NoSim] [-NoWsl] [-WslDistro Ubuntu] [-WslLink <wsl path>] [-FreeCADDir <dir>] [-InstallFusion] [-OtherCad 'SolidWorks,...'|none] [-IfBehind]
#   Every part is optional: venv, models, freecad, wsl, sim, cursor, cleanup (-Pieces/-Skip, or a menu on double-click;
#   default: the last choice saved in the setup stamp plus any part added since, else all). -NoModels/-NoVenv/-NoSim/-NoWsl
#   still work (they skip that part). -WhatIf prints the plan and changes nothing. The Desktop shortcut "handbuilt-cad
#   setup" is always made (the owner, 2026-12-22); a saved or given part "shortcut" is accepted and means nothing more.
#   CAD programs (DECISIONS 2026-12-22): part freecad finds FreeCAD or installs the pinned portable one for this user;
#   part wsl installs WSL with Ubuntu when it is missing (one Windows permission prompt, maybe a restart: exit 6, re-run);
#   Fusion is never installed unasked: a missing Fusion is offered (y/N) on an interactive run, or -InstallFusion; other
#   CAD programs (SolidWorks and the like) are found or typed in (-OtherCad) and only recorded in local.toml [apps], so
#   Claude knows they are there. -NoPopup: no window or prompt of any kind (the automatic re-run): a missing WSL stops.
#   Refuses a first setup on a PC with too little free disk space (-MinFreeGB, default 20), and any run on a PC with a do-not-install marker file
#   (%LOCALAPPDATA%\handbuilt-cad-no-install), so a small PC never gets the CAD toolkit by accident.
#   Waits for running CAD jobs: exit 7 and nothing changed when one uses the same Python (scripts/cad-jobs.ps1 lists them).
#   One setup at a time per PC: exit 9 and nothing changed when another one is running. -IfBehind (the automatic re-run):
#   exit 0 and nothing changed when this PC is already at this version or a newer one, so a second session has nothing to redo.
#   Also links this clone into WSL (~/projects/handbuilt-cad) and runs the WSL half (setup.sh) there, so this one command
#   does the whole toolkit install. -NoWsl skips it. Chat, Cowork, and Claude Code get skills when the handbuilt-cad
#   plugin is on for the claude.ai account. This script does not add that plugin and does not copy skills onto this machine.
#   -Quiet is accepted and ignored.
param([switch]$NoModels, [switch]$NoVenv, [switch]$NoSim, [switch]$NoWsl, [switch]$NoPopup, [switch]$Quiet, [string]$WslDistro = 'Ubuntu', [string]$WslLink = '', [string]$FreeCADDir = '',
      [string[]]$Pieces, [string[]]$Skip, [switch]$WhatIf, [int]$MinFreeGB = 20, [switch]$NoRelocate, [switch]$UsePackageHome,
      [switch]$InstallFusion, [string[]]$OtherCad, [switch]$IfBehind)
$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot
$Local = $env:LOCALAPPDATA; if (-not $Local) { $Local = Join-Path $env:USERPROFILE 'AppData\Local' }
$StampDir = Join-Path $Local 'handbuilt-cad'
$StampFile = Join-Path $StampDir 'setup-id.json'
$PkgHome = Join-Path $StampDir 'package'
$oldStamp = $null
try { if (Test-Path -LiteralPath $StampFile) { $oldStamp = Get-Content -LiteralPath $StampFile -Raw | ConvertFrom-Json } } catch { }

# 0a. Never on a PC that must not get the CAD toolkit: a do-not-install marker, or (first setup only, no stamp yet)
#     too little free disk space. A PC that is already set up is not refused for a later low-disk re-run.
$noInstall = Join-Path $Local 'handbuilt-cad-no-install'
if (Test-Path -LiteralPath $noInstall) { Write-Host "STOP: this PC is marked do-not-install for handbuilt-cad ($noInstall). Nothing changed." -ForegroundColor Red; exit 4 }
if (-not $oldStamp) { try {
  $drive = [IO.Path]::GetPathRoot($Local)
  $free = [math]::Floor((New-Object IO.DriveInfo $drive).AvailableFreeSpace / 1GB)
  if ($free -lt $MinFreeGB) { Write-Host "STOP: only $free GB free on $drive; handbuilt-cad setup needs at least $MinFreeGB GB (Python, the CAD libraries, WSL packages and sim tools). Nothing changed." -ForegroundColor Red; exit 4 }
} catch { Write-Host "free space on the system drive could not be read; continuing" } }

# 0a1. One setup at a time on this PC (DECISIONS 2026-12-24): two sessions can both find it behind. The lock ends with this
#      run (the finally at the end of this file), also when it stops early; a named lock this PC refuses is no reason to stop.
$lock = $null
if (-not $WhatIf) {
  try { $lock = New-Object System.Threading.Mutex($false, 'Global\handbuilt-cad-setup') } catch { }
  if ($lock) {
    try { $mine = $lock.WaitOne(0) } catch [System.Threading.AbandonedMutexException] { $mine = $true }
    if (-not $mine) { Write-Host 'SKIPPED: another CAD setup is already running on this PC. Nothing changed; there is nothing to do here.'; exit 9 }
  }
}
try {
if ($IfBehind) {
  # Read the stamp again: the setup that held the lock a moment ago may have just written it.
  $have = ''; try { $have = [string]([IO.File]::ReadAllText($StampFile) | ConvertFrom-Json).setup_id } catch { }
  $own = ''; try { $own = [IO.File]::ReadAllText((Join-Path $Root 'SETUP-ID')).Trim() } catch { }
  $known = @(Get-Content -LiteralPath (Join-Path $Root 'SETUP-ID-HISTORY') -ErrorAction SilentlyContinue | ForEach-Object { $_.Trim() } | Where-Object { $_ })
  if ($have -and ($have -eq $own -or ($known.Count -and $known -notcontains $have))) {
    Write-Host "The CAD setup on this PC is already up to date ($have). Nothing to do."; exit 0
  }
}

# 0a2. Never under a running CAD job (DECISIONS 2026-12-23): builds use the same Python environments, and a clone or package
#      that changes under them breaks them. Read-only look, before anything changes; it never stops the job.
if (-not $WhatIf) {
  $jobs = @(& (Join-Path (Join-Path $Root 'scripts') 'cad-jobs.ps1') -Root $Root -WslDistro $WslDistro)
  if ($LASTEXITCODE) {
    foreach ($j in $jobs) { Write-Host $j }
    Write-Host 'WAIT: setup did not run and nothing changed: a CAD job uses the same Python (or could not be ruled out). Run setup again when it has finished.' -ForegroundColor Yellow
    exit 7
  }
}

# 0b. Package home. A plugin copy's folder changes with every version and a download is temporary, so a package that
#     is not a git checkout is copied to %LOCALAPPDATA%\handbuilt-cad\package and run from there with the same parameters.
#     The Windows .venv, .tools and local.toml there are kept across the copy. A PC that already runs the toolkit from a
#     clone keeps that clone: update it with git pull --ff-only and run its setup.ps1 (or pass -UsePackageHome to move).
$inClone = Test-Path -LiteralPath (Join-Path $Root '.git')
$atHome = ([IO.Path]::GetFullPath($Root).TrimEnd('\')) -ieq ([IO.Path]::GetFullPath($PkgHome).TrimEnd('\'))
if (-not $inClone -and -not $atHome -and -not $NoRelocate) {
  $prev = if ($oldStamp) { [string]$oldStamp.clone } else { '' }
  if ($prev -and -not $UsePackageHome -and (Test-Path -LiteralPath (Join-Path $prev '.git'))) {
    Write-Host "This PC runs the CAD toolkit from the clone $prev. Update that clone (git -C `"$prev`" pull --ff-only) and run its setup.ps1, or re-run with -UsePackageHome to move to the package home. Nothing changed." -ForegroundColor Yellow
    exit 5
  }
  if ($WhatIf) { Write-Host "WOULD copy this package ($Root) to the package home $PkgHome and run from there." }
  else {
    Write-Host "Copying the package to its fixed home: $PkgHome"
    $new = "$PkgHome.new"
    try {
      if (Test-Path -LiteralPath $new) { Remove-Item -LiteralPath $new -Recurse -Force }
      New-Item -ItemType Directory -Path $new -Force | Out-Null
      Get-ChildItem -LiteralPath $Root -Force | Where-Object { @('.git', '.in_use', '.venv', '.tools', 'local.toml', '__pycache__', '.pytest_cache') -notcontains $_.Name } |
        ForEach-Object { Copy-Item -LiteralPath $_.FullName -Destination $new -Recurse -Force }
      foreach ($keep in '.venv', '.tools', 'local.toml') {
        $old = Join-Path $PkgHome $keep
        if (Test-Path -LiteralPath $old) { Move-Item -LiteralPath $old -Destination (Join-Path $new $keep) }
      }
      if (Test-Path -LiteralPath $PkgHome) { Remove-Item -LiteralPath $PkgHome -Recurse -Force }
      Rename-Item -LiteralPath $new -NewName (Split-Path $PkgHome -Leaf)
    } catch {
      Write-Host "Could not copy the package to $PkgHome -- $($_.Exception.Message)" -ForegroundColor Red
      if (Test-Path -LiteralPath $new) { Remove-Item -LiteralPath $new -Recurse -Force -ErrorAction SilentlyContinue }
      exit 1
    }
    $fwd = @{}; foreach ($k in $PSBoundParameters.Keys) { $fwd[$k] = $PSBoundParameters[$k] }
    & (Join-Path $PkgHome 'setup.ps1') @fwd
    exit $LASTEXITCODE
  }
}

# 0c. Parts. Every part is optional.
$PartText = [ordered]@{
  venv     = 'Windows Python and the CAD libraries (.venv)'
  models   = 'the models folder (finished STEP files)'
  freecad  = 'FreeCAD: use the one on this PC, or install FreeCAD for this user when there is none (about 2.5 GB)'
  wsl      = 'WSL: install WSL with Ubuntu when missing, then the link to this toolkit, the Linux Python and CAD libraries, the parts home, CAD_HOME'
  sim      = 'simulation tools in WSL (meshing and solvers, sim venv)'
  cfd      = 'OpenFOAM (CFD) and Elmer (heat, multiphysics) in WSL; off unless named, about 3 GB, Elmer builds for about 15 minutes'
  cursor   = 'the Cursor copy of the plugin'
  cleanup  = 'remove the extra command-line plugin copy where the claude.ai copy is already there'
}
# Parts offered before the stamp recorded 'offered'. A part added since is switched on for a saved choice, so the
# automatic re-run after an update installs it too (FreeCAD: the owner wants it installed by the plugin).
$OldOffered = @('venv', 'models', 'wsl', 'sim', 'cursor', 'shortcut', 'cleanup')
# Parts that are never on by default: not in 'all', not switched on as new for a saved choice; only when named (X1 a).
$OptIn = @('cfd')
$norm = { param($x) @($x | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim().ToLowerInvariant() } | Where-Object { $_ -and $_ -ne 'shortcut' }) }
$fromSaved = $false
$added = @()
if ($Pieces) { $want = & $norm $Pieces }
else {
  $want = @(); if ($oldStamp -and $oldStamp.pieces) { $want = @(& $norm $oldStamp.pieces) }
  $fromSaved = [bool]($oldStamp -and $oldStamp.pieces)
  if ($fromSaved) {
    $offered = if ($oldStamp.offered) { @($oldStamp.offered) } else { $OldOffered }
    $added = @($PartText.Keys | Where-Object { $offered -notcontains $_ -and $OptIn -notcontains $_ })
    $want += $added
  }
  if (-not $want.Count -and -not $fromSaved) { $want = @('all') }
}
if ($want -contains 'all') { $want = @(@($want | Where-Object { $_ -ne 'all' }) + @($PartText.Keys | Where-Object { $OptIn -notcontains $_ })) }
$skipList = & $norm $Skip
if ($NoVenv) { $skipList += 'venv' }; if ($NoModels) { $skipList += 'models' }; if ($NoSim) { $skipList += 'sim' }; if ($NoWsl) { $skipList += 'wsl' }
$bad = @(@($want) + @($skipList) | Where-Object { -not $PartText.Contains($_) })
if ($bad.Count) { Write-Host ("Unknown part(s): " + ($bad -join ', ') + '. Use: ' + (@($PartText.Keys) -join ', ') + ', all') -ForegroundColor Red; exit 2 }
$Chosen = New-Object System.Collections.Generic.List[string]
foreach ($k in $PartText.Keys) { if ($want -contains $k -and $skipList -notcontains $k) { $Chosen.Add($k) } }
$interactive = -not $Pieces -and -not $WhatIf -and -not $env:CI -and [Environment]::UserInteractive
if ($interactive) { try { $interactive = -not [Console]::IsInputRedirected } catch { $interactive = $false } }
if ($interactive) {
  while ($true) {
    Write-Host ''
    Write-Host 'Parts to set up on this PC (type a number to switch it on or off, then Enter; Enter alone to go on):'
    $i = 0
    foreach ($k in $PartText.Keys) { $i++; Write-Host ("  {0}. [{1}] {2,-8} {3}" -f $i, $(if ($Chosen.Contains($k)) { 'x' } else { ' ' }), $k, $PartText[$k]) }
    $ans = Read-Host 'Number'
    if (-not $ans) { break }
    $n = 0
    if ([int]::TryParse($ans.Trim(), [ref]$n) -and $n -ge 1 -and $n -le $PartText.Count) {
      $k = @($PartText.Keys)[$n - 1]
      if ($Chosen.Contains($k)) { [void]$Chosen.Remove($k) } else { $Chosen.Add($k) }
    }
  }
}
$NoVenv = -not $Chosen.Contains('venv'); $NoModels = -not $Chosen.Contains('models')
$NoWsl = -not $Chosen.Contains('wsl'); $NoSim = -not $Chosen.Contains('sim')
if (-not $NoSim -and $NoWsl) { Write-Host 'Note: part sim runs inside WSL, so it is skipped when part wsl is not chosen.' -ForegroundColor Yellow; $NoSim = $true; [void]$Chosen.Remove('sim') }
if ($Chosen.Contains('cfd') -and $NoWsl) { Write-Host 'Note: part cfd runs inside WSL, so it is skipped when part wsl is not chosen.' -ForegroundColor Yellow; [void]$Chosen.Remove('cfd') }
# 0d. CAD programs (DECISIONS 2026-12-22). Finding them only reads; nothing is installed before the dry-run exit.
#     FreeCAD pin: keep in step with cad-tools.lock.yaml (tests/test_cad_apps_setup.py checks it).
$FcVer = '1.1.4'
$FcUrl = "https://github.com/FreeCAD/FreeCAD/releases/download/$FcVer/FreeCAD_$FcVer-Windows-x86_64-py311.7z"
$FcSha = '4828741fc91ee37fafcdb97a1abacb18b04ba451ac4372d9ff7a7349b36f4d6d'
$FcHome = Join-Path $Local "Programs\FreeCAD $FcVer"   # per user, no admin; outside the toolkit, so uninstall never touches it
$FusionUrl = 'https://dl.appstreaming.autodesk.com/production/installers/Fusion%20Client%20Downloader.exe'
function Get-LocalSetting($section, $key) {
  $f = Join-Path $Root 'local.toml'
  if (-not (Test-Path -LiteralPath $f)) { return '' }
  $sec = ''
  foreach ($line in Get-Content -LiteralPath $f) {
    if ($line -match '^\s*\[([^\]]*)\]') { $sec = $Matches[1].Trim(); continue }
    if ($sec -ne $section) { continue }
    if ($line -match ("^\s*" + [regex]::Escape($key) + "\s*=\s*'([^']*)'")) { return $Matches[1] }
    if ($line -match ("^\s*" + [regex]::Escape($key) + '\s*=\s*"((?:[^"\\]|\\.)*)"')) { return ($Matches[1] -replace '\\\\', '\') }
  }
  return ''
}
function ConvertTo-TomlString($v) {
  if ($v -notmatch "'" -and $v -notmatch '[\r\n]') { return "'$v'" }
  return '"' + (($v -replace '[\r\n]', ' ') -replace '\\', '\\' -replace '"', '\"') + '"'
}
# Set one key in local.toml in place: the value of an existing line is replaced (its comment kept), a missing key goes
# under its section, a missing section is added at the end. Nothing else in the file changes.
function Set-LocalSetting($section, $key, $value) {
  $f = Join-Path $Root 'local.toml'
  $lines = New-Object System.Collections.Generic.List[string]
  if (Test-Path -LiteralPath $f) { foreach ($l in [IO.File]::ReadAllLines($f)) { $lines.Add($l) } }
  $val = ConvertTo-TomlString $value
  $sec = ''; $head = -1; $done = $false
  $keyRx = "^(\s*" + [regex]::Escape($key) + "\s*=\s*)(""(?:[^""\\]|\\.)*""|'[^']*')(.*)$"
  for ($i = 0; $i -lt $lines.Count; $i++) {
    if ($lines[$i] -match '^\s*\[([^\]]*)\]') { $sec = $Matches[1].Trim(); if ($sec -eq $section) { $head = $i }; continue }
    if ($sec -eq $section -and $lines[$i] -match $keyRx) { $lines[$i] = $Matches[1] + $val + $Matches[3]; $done = $true; break }
  }
  if (-not $done) {
    if ($head -ge 0) { $lines.Insert($head + 1, "$key = $val") }
    else { if ($lines.Count -and $lines[$lines.Count - 1].Trim()) { $lines.Add('') }; $lines.Add("[$section]"); $lines.Add("$key = $val") }
  }
  [IO.File]::WriteAllText($f, (($lines -join "`r`n") + "`r`n"), (New-Object Text.UTF8Encoding $false))
}
function Get-UninstallRows {
  $keys = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*', 'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*',
          'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*'
  @(Get-ItemProperty $keys -ErrorAction SilentlyContinue | Where-Object { $_.PSObject.Properties.Name -contains 'DisplayName' -and $_.DisplayName })
}
function Test-FreeCADDir($d) { [bool]($d -and (Test-Path -LiteralPath (Join-Path (Join-Path $d 'bin') 'freecad.exe'))) }
# FreeCAD: FREECAD_DIR, local.toml freecad_dir, the folder this setup installs to, installed programs, then FreeCAD*
# folders in the usual program folders and in a _tools or tools folder next to the toolkit's parent folders.
function Find-FreeCAD {
  $c = New-Object System.Collections.Generic.List[string]
  foreach ($d in @($FreeCADDir, $env:FREECAD_DIR, (Get-LocalSetting 'paths' 'freecad_dir'), $FcHome)) { if ($d) { $c.Add($d) } }
  foreach ($r in Get-UninstallRows | Where-Object { $_.DisplayName -match '^FreeCAD' }) {
    if ($r.InstallLocation) { $c.Add($r.InstallLocation) }
    if ($r.DisplayIcon) { $c.Add((Split-Path (Split-Path ($r.DisplayIcon -replace ',\d+$', '' -replace '"', '')) -Parent)) }
  }
  $roots = @($env:ProgramFiles, (Join-Path $Local 'Programs'))
  if ($env:SystemDrive) { $roots += $env:SystemDrive + '\' }
  $anc = @($Root); if ($oldStamp -and $oldStamp.clone) { $anc += [string]$oldStamp.clone }
  foreach ($a in $anc) { $p = $a; for ($n = 0; $n -lt 3 -and $p; $n++) { $p = Split-Path $p -Parent; if ($p) { $roots += (Join-Path $p '_tools'), (Join-Path $p 'tools') } } }
  foreach ($r in $roots) {
    if ($r -and (Test-Path -LiteralPath $r)) {
      Get-ChildItem -LiteralPath $r -Directory -Filter 'FreeCAD*' -ErrorAction SilentlyContinue | Sort-Object Name -Descending | ForEach-Object { $c.Add($_.FullName) }
    }
  }
  foreach ($d in $c) { if (Test-FreeCADDir $d) { return [IO.Path]::GetFullPath($d).TrimEnd('\') } }
  return ''
}
# Fusion: the per-user install (Fusion Client Downloader) or the all-users one; newest Fusion360.exe.
function Find-Fusion {
  $bases = @(Join-Path $Local 'Autodesk\webdeploy\production')
  if ($env:ProgramFiles) { $bases += Join-Path $env:ProgramFiles 'Autodesk\webdeploy\production' }
  foreach ($b in $bases) {
    if (Test-Path -LiteralPath $b) {
      $exe = Get-ChildItem -LiteralPath $b -Directory -ErrorAction SilentlyContinue | ForEach-Object { Join-Path $_.FullName 'Fusion360.exe' } |
             Where-Object { Test-Path -LiteralPath $_ } | Sort-Object { (Get-Item -LiteralPath $_).LastWriteTime } -Descending | Select-Object -First 1
      if ($exe) { return $exe }
    }
  }
  return ''
}
# Other CAD programs Claude might be able to use: found from the installed-programs list (main programs only, not
# their add-ins), shown as "name (folder)". Only recorded, never installed or changed.
function Find-OtherCad {
  $pat = '^(SOLIDWORKS \d{4}( SP\d+)?|Autodesk Inventor( Professional)? \d{4}|AutoCAD( \w+)? \d{4}|(Autodesk )?Alias \w+ \d{4}|Solid Edge \d{4}|Siemens Solid Edge.*|Rhinoceros \d+.*|Blender|KiCad \d+(\.\d+)?|OpenSCAD.*|PTC Creo.*Parametric.*|Onshape)$'
  $seen = @{}
  foreach ($r in Get-UninstallRows | Where-Object { ($_.DisplayName -replace '\s*\((current user|remove only)\)', '').Trim() -match $pat -and $_.DisplayName -notmatch 'Add-In|Plug-In|HotFix|Visualize' } | Sort-Object DisplayName) {
    $name = ($r.DisplayName -replace '\s*\((current user|remove only)\)', '').Trim()
    if ($seen.ContainsKey($name)) { continue }
    $seen[$name] = $true
    if ($r.InstallLocation) { "$name ($($r.InstallLocation.TrimEnd('\')))" } else { $name }
  }
}
function Test-WslDistro {
  if (-not (Get-Command wsl.exe -ErrorAction SilentlyContinue)) { return $false }
  try { $l = (& wsl.exe --list --quiet 2>$null) -replace "`0", '' | ForEach-Object { $_.Trim() } | Where-Object { $_ } } catch { $l = @() }
  return (@($l) -contains $WslDistro)
}
$FcFound = if ($Chosen.Contains('freecad')) { Find-FreeCAD } else { '' }
$FusionFound = Find-Fusion
$OtherFound = @(Find-OtherCad)
$WslFound = if ($Chosen.Contains('wsl')) { Test-WslDistro } else { $true }
# Questions only on a run a person started by hand (the menu showed); an agent passes -InstallFusion / -OtherCad.
$DoFusion = [bool]$InstallFusion
$Typed = @(); $TypedGiven = $false
if ($OtherCad) { $TypedGiven = $true; $Typed = @($OtherCad | ForEach-Object { $_ -split '[,;]' } | ForEach-Object { $_.Trim() } | Where-Object { $_ -and $_ -ine 'none' }) }
if ($interactive -and -not $NoPopup) {
  if (-not $FusionFound -and -not $DoFusion) {
    $a = Read-Host 'Autodesk Fusion is not installed. Install it now (you sign in with your Autodesk account the first time you open it)? y/N'
    $DoFusion = $a -match '^\s*y'
  }
  if (-not $TypedGiven) {
    if ($OtherFound.Count) { Write-Host ('Other CAD programs found on this PC: ' + ($OtherFound -join '; ')) }
    $a = Read-Host 'Any other CAD program on this PC that Claude might use (for example SolidWorks)? Names, separated by commas; Enter for none'
    if ($a) { $TypedGiven = $true; $Typed = @($a -split '[,;]' | ForEach-Object { $_.Trim() } | Where-Object { $_ }) }
  }
}
Write-Host ("handbuilt-cad setup in $Root" + $(if ($WhatIf) { '  (DRY RUN: nothing will change)' } else { '' }))
Write-Host ("Parts: " + $(if ($Chosen.Count) { $Chosen -join ', ' } else { 'none' }) + $(if ($fromSaved -and -not $interactive) { ' (as chosen last time)' } else { '' }))
if ($added.Count) { Write-Host ("New since last time, switched on: " + ($added -join ', ')) }
if ($WhatIf) {
  foreach ($k in $PartText.Keys) { Write-Host ("  {0} {1,-8} {2}" -f $(if ($Chosen.Contains($k)) { 'WOULD' } else { 'SKIP ' }), $k, $PartText[$k]) }
  if ($inClone) { Write-Host '  WOULD  hooks    pinned gitleaks and the repo hooks (a clone only)' }
  Write-Host '  WOULD  shortcut Desktop shortcut "handbuilt-cad setup" (always made)'
  if ($Chosen.Contains('freecad')) {
    if ($FcFound) { Write-Host "  FOUND  freecad  $FcFound (WOULD record it as freecad_dir)" }
    else { Write-Host "  WOULD  freecad  install FreeCAD $FcVer for this user into $FcHome (418 MB download, about 2.5 GB unpacked)" }
  }
  if ($FreeCADDir -or ($Chosen.Contains('freecad') -and $Chosen.Contains('sim'))) { Write-Host "  WOULD  freecad  WSL solver wrappers into the FreeCAD folder (only missing ones)" }
  if ($Chosen.Contains('wsl') -and -not $WslFound) { Write-Host "  WOULD  wsl      install WSL with $WslDistro (one Windows permission prompt; Ubuntu asks for a Linux user name and password; a restart may be needed, then run setup again)" }
  if ($FusionFound) { Write-Host "  FOUND  fusion   $FusionFound" }
  elseif ($DoFusion) { Write-Host '  WOULD  fusion   install Autodesk Fusion for this user (-InstallFusion)' }
  else { Write-Host '  ASK    fusion   not installed: a run by hand asks whether to install it; an agent asks you, then passes -InstallFusion' }
  Write-Host ('  FOUND  other    ' + $(if ($OtherFound.Count) { $OtherFound -join '; ' } else { 'no other CAD program found' }) + ' (recorded in local.toml [apps]; add more with -OtherCad)')
  if ($Chosen.Contains('cleanup')) { & (Join-Path $Root 'scripts\retire-cli-copy.ps1') -WhatIf }
  Write-Host "  WOULD  stamp    $StampFile"
  Write-Host 'Dry run only. Nothing was changed.'
  exit 0
}
Set-Location $Root
$GlVer = (Get-Content "$Root\.gitleaks-version" -Raw).Trim()
$GlSha = 'd29144deff3a68aa93ced33dddf84b7fdc26070add4aa0f4513094c8332afc4e'  # gitleaks_8.30.1_windows_x64.zip
$UvVer = '0.13.0'
$UvSha = '088962f9e7b7bd9ea740c04c650b2a21c8928c345bd99ac24350dc924dba656c'  # uv-x86_64-pc-windows-msvc.zip
$Tools = Join-Path $Root '.tools'
New-Item -ItemType Directory -Force $Tools | Out-Null

function Get-Pinned($url, $sha, $zip) {
  Invoke-WebRequest -UseBasicParsing $url -OutFile $zip
  $h = (Get-FileHash $zip -Algorithm SHA256).Hash.ToLower()
  if ($h -ne $sha) { Remove-Item $zip; throw "sha256 mismatch for $url" }
  Expand-Archive $zip -DestinationPath $Tools -Force; Remove-Item $zip
}

# 1. pinned gitleaks + hooks path (a clone only: they guard commits to this repo; the package home has no git)
if ($inClone) {
$gl = Join-Path $Tools 'gitleaks.exe'
if (-not (Test-Path $gl) -or ((& $gl version) -replace 'v','') -ne $GlVer) {
  Get-Pinned "https://github.com/gitleaks/gitleaks/releases/download/v$GlVer/gitleaks_${GlVer}_windows_x64.zip" $GlSha "$Tools\gl.zip"
}
$hp = (git config --get core.hooksPath) 2>$null
if (-not $hp -or $hp -eq '.githooks') { git config core.hooksPath .githooks; Write-Host "gitleaks $(& $gl version); hooks path: .githooks" }
else { Write-Host "gitleaks $(& $gl version); hooks path kept $hp (not changed). To keep this repo's guard and gitleaks, have that hook manager also run .githooks." }
} else { Write-Host 'repo hooks: skipped (not a git checkout; nothing here is committed)' }

# 2. Windows venv (<repo>\.venv, optional). The WSL half keeps its Linux venv outside the repo (~/.venvs/handbuilt-cad).
if ($NoVenv) { Write-Host 'Windows venv: skipped (part venv not chosen)' }
else {
  $uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
  if (-not $uv -or ((& $uv --version).Split(' ')[1]) -ne $UvVer) {
    $uv = Join-Path $Tools 'uv.exe'
    if (-not (Test-Path $uv)) { Get-Pinned "https://github.com/astral-sh/uv/releases/download/$UvVer/uv-x86_64-pc-windows-msvc.zip" $UvSha "$Tools\uv.zip" }
  }
  & $uv python install (Get-Content "$Root\.python-version" -Raw).Trim()
  & $uv sync --frozen
}

# 3. local settings
if (-not (Test-Path "$Root\local.toml")) { Copy-Item "$Root\local.toml.example" "$Root\local.toml" }

# 4. models folder. Order: $env:MODELS_DIR, then [paths] models_dir in local.toml, then <Desktop>\models.
#    <Desktop> is the OneDrive Desktop when OneDrive keeps one (even if the Windows Desktop known folder
#    was not redirected to it), else [Environment]::GetFolderPath('Desktop'). An existing folder is never touched.
function Get-RealDesktop {
  $d = [Environment]::GetFolderPath('Desktop')
  foreach ($o in @($env:OneDriveConsumer, $env:OneDrive, $env:OneDriveCommercial)) {
    if ($o -and -not $d.StartsWith($o, [StringComparison]::OrdinalIgnoreCase)) {
      $od = Join-Path $o 'Desktop'
      if (Test-Path -LiteralPath $od -PathType Container) { return $od }
    }
  }
  return $d
}
function Get-LocalModelsDir {
  $f = Join-Path $Root 'local.toml'
  if (-not (Test-Path -LiteralPath $f)) { return '' }
  foreach ($line in Get-Content -LiteralPath $f) {
    if ($line -match "^\s*models_dir\s*=\s*'([^']*)'") { return $Matches[1] }
    if ($line -match '^\s*models_dir\s*=\s*"((?:[^"\\]|\\.)*)"') { return ($Matches[1] -replace '\\\\', '\') }
  }
  return ''
}
$models = if ($env:MODELS_DIR) { $env:MODELS_DIR }
          elseif ($lm = Get-LocalModelsDir) { $lm }
          else { Join-Path (Get-RealDesktop) 'models' }
if ($NoModels) { Write-Host "models folder: $models (not created: -NoModels)" }
elseif (Test-Path -LiteralPath $models -PathType Container) { Write-Host "models folder: $models (exists, left as is)" }
elseif (Test-Path -LiteralPath $models) { throw "models folder: STOP: $models exists but is not a folder (a file?). Nothing changed. Rename or remove it, or set MODELS_DIR / [paths] models_dir to a folder, then re-run." }
else { New-Item -ItemType Directory -Path $models | Out-Null; Write-Host "models folder: created $models" }
# Part build scripts and their run outputs live in WSL/Linux (~/cad-parts, HBCAD_PARTS_HOME); setup.sh in WSL creates that folder.
Write-Host "parts home: created by setup.sh in WSL (~/cad-parts, step 6 below), not on Windows"
# 4b. folder notes (models folder and parts home) have one writer, tools/folder_notes.py, run by setup.sh step 5d in WSL.
if (-not $NoModels) { Write-Host "models notes: added by setup.sh in WSL (tools/folder_notes.py, step 6 below), not on Windows" }

# 4c. claude.ai plugin. This script cannot add it and does not copy skills onto this machine.
#     A true enabledPlugins entry can show the plugin after Claude Code has signed in to that account.
function Get-HandbuiltClaudeAiLine {
  $id = 'handbuilt-cad@handbuilt-cad-plugins'
  $ok = 'The handbuilt-cad plugin is present on claude.ai.'
  $missing = 'WARN: handbuilt-cad plugin not added on claude.ai yet: add catalog living-relation/handbuilt-cad and turn on handbuilt-cad.'
  $settings = Join-Path $env:USERPROFILE '.claude\settings.json'
  if (Test-Path -LiteralPath $settings) {
    try {
      $j = Get-Content -LiteralPath $settings -Raw -ErrorAction Stop | ConvertFrom-Json
      $ep = $j.enabledPlugins
      if ($null -ne $ep -and $ep.PSObject.Properties.Name -contains $id) {
        $val = $ep.PSObject.Properties[$id].Value
        if ($val -eq $true) { return $ok }
      }
    } catch {}
  }
  # The claude.ai synced copy (the normal channel; part cleanup removes the old command-line entry above):
  # <config>\plugins\synced\<account>\manifest.json lists handbuilt-cad. Any Claude config folder counts.
  $cfgs = @(Get-ChildItem -LiteralPath $env:USERPROFILE -Directory -Filter '.claude*' -Force -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName })
  if ($env:CLAUDE_CONFIG_DIR) { $cfgs += $env:CLAUDE_CONFIG_DIR }
  foreach ($cfg in $cfgs) {
    foreach ($m in @(Get-ChildItem -LiteralPath (Join-Path $cfg (Join-Path 'plugins' 'synced')) -Directory -ErrorAction SilentlyContinue)) {
      try {
        $man = Get-Content -LiteralPath (Join-Path $m.FullName 'manifest.json') -Raw -ErrorAction Stop | ConvertFrom-Json
        if (@($man.plugins | Where-Object { $_.name -eq 'handbuilt-cad' }).Count) { return $ok }
      } catch {}
    }
  }
  return $missing
}
Write-Host (Get-HandbuiltClaudeAiLine)

# 5. Desktop shortcut, always (the owner, 2026-12-22: when Claude is told to set the plugin up, the shortcut is put there
#    too). "handbuilt-cad setup" runs pc-setup.ps1 in this toolkit folder, which finds the newest handbuilt-cad on this PC
#    (else downloads it) and runs setup again, with the menu. Replaced each run. Made before the WSL step, so a restart
#    that WSL needs can be followed by a double-click on it.
try {
  $desk = [Environment]::GetFolderPath('Desktop')
  $lnk = Join-Path $desk 'handbuilt-cad setup.lnk'
  $sh = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
  $sh.TargetPath = 'powershell.exe'
  $sh.Arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$(Join-Path $Root 'pc-setup.ps1')`""
  $sh.WorkingDirectory = $Root
  $sh.Description = 'Set up or update handbuilt-cad on this PC (no clone needed)'
  $sh.Save()
  Write-Host "shortcut: $lnk"
} catch { Write-Host "shortcut: could not be made ($($_.Exception.Message))" }

# 5b. FreeCAD (part freecad): the FreeCAD already on this PC, else the pinned portable FreeCAD unpacked for this user
#     (no admin; Windows' own tar reads .7z), with a Start menu entry. Its folder goes into local.toml as freecad_dir.
#     Outside software: uninstall never removes it.
$FcDir = $FcFound
if ($Chosen.Contains('freecad')) {
  if ($FcDir) { Write-Host "FreeCAD: found $FcDir" }
  else {
    Write-Host "FreeCAD: none found; installing FreeCAD $FcVer for this user into $FcHome (418 MB download, a few minutes)"
    $oldPP = $ProgressPreference; $ProgressPreference = 'SilentlyContinue'   # Windows PowerShell 5.1 downloads far slower with the progress bar
    $fz = Join-Path $env:TEMP "handbuilt-cad-FreeCAD_$FcVer.7z"
    $part = "$FcHome.part"
    try {
      Invoke-WebRequest -UseBasicParsing $FcUrl -OutFile $fz
      $h = (Get-FileHash $fz -Algorithm SHA256).Hash.ToLower()
      if ($h -ne $FcSha) { throw "the download's sha256 is $h, not the pinned $FcSha" }
      if (Test-Path -LiteralPath $part) { Remove-Item -LiteralPath $part -Recurse -Force }
      New-Item -ItemType Directory -Force $part | Out-Null
      & (Join-Path $env:SystemRoot 'System32\tar.exe') -xf $fz -C $part   # by full path: a Git Bash tar earlier on PATH can't read .7z
      if ($LASTEXITCODE -ne 0) { throw "tar could not unpack it (exit $LASTEXITCODE)" }
      $inner = if (Test-FreeCADDir $part) { $part } else { Get-ChildItem -LiteralPath $part -Directory | Where-Object { Test-FreeCADDir $_.FullName } | Select-Object -First 1 -ExpandProperty FullName }
      if (-not $inner) { throw 'no bin\freecad.exe in the unpacked files' }
      if (Test-Path -LiteralPath $FcHome) { throw "$FcHome exists but holds no bin\freecad.exe; it was left as it is" }
      Move-Item -LiteralPath $inner -Destination $FcHome
      if (Test-Path -LiteralPath $part) { Remove-Item -LiteralPath $part -Recurse -Force }
    } catch {
      if (Test-Path -LiteralPath $part) { Remove-Item -LiteralPath $part -Recurse -Force -ErrorAction SilentlyContinue }
      throw "FreeCAD: install failed ($($_.Exception.Message)). Nothing was left half-done; re-run setup, or skip part freecad."
    } finally {
      if (Test-Path -LiteralPath $fz) { Remove-Item -LiteralPath $fz -Force -ErrorAction SilentlyContinue }
      $ProgressPreference = $oldPP
    }
    $FcDir = $FcHome
    try {
      $menu = Join-Path ([Environment]::GetFolderPath('Programs')) "FreeCAD $FcVer.lnk"
      $sc = (New-Object -ComObject WScript.Shell).CreateShortcut($menu)
      $sc.TargetPath = Join-Path $FcDir 'bin\freecad.exe'; $sc.WorkingDirectory = Join-Path $FcDir 'bin'; $sc.Save()
      Write-Host "FreeCAD: installed $FcDir (Start menu: FreeCAD $FcVer)"
    } catch { Write-Host "FreeCAD: installed $FcDir (no Start menu entry: $($_.Exception.Message))" }
  }
  if ((Get-LocalSetting 'paths' 'freecad_dir') -ne $FcDir) { Set-LocalSetting 'paths' 'freecad_dir' $FcDir; Write-Host "FreeCAD: local.toml freecad_dir = $FcDir" }
} else { Write-Host 'FreeCAD: skipped (part freecad not chosen)' }
# 5c. FreeCAD launcher wrappers for the WSL solvers: into -FreeCADDir, or the FreeCAD folder when parts freecad and sim
#     are both chosen. Only missing ones; never overwrites (uninstall removes only unchanged copies).
$wrapDir = if ($FreeCADDir) { $FreeCADDir } elseif ($FcDir -and $Chosen.Contains('sim')) { $FcDir } else { '' }
if ($wrapDir) {
  foreach ($b in Get-ChildItem "$Root\sim\freecad\*.bat" -ErrorAction SilentlyContinue) {
    $dst = Join-Path $wrapDir $b.Name
    if (Test-Path $dst) { Write-Host "skip $dst (exists)" } else { Copy-Item $b.FullName $dst; Write-Host "added $dst" }
  }
}
# 5d. Autodesk Fusion: never installed unasked. A missing Fusion was offered above (a run by hand) or asked for with
#     -InstallFusion. The per-user Fusion Client Downloader (no admin; Autodesk's "How to deploy Autodesk Fusion":
#     --quiet runs it silently), checked for a valid Autodesk signature before it runs. A failure is a warning: Fusion
#     is optional, so it never stops the rest of setup.
if (-not $FusionFound -and $DoFusion) {
  $fx = Join-Path $env:TEMP 'handbuilt-cad-Fusion Client Downloader.exe'
  $oldPP = $ProgressPreference; $ProgressPreference = 'SilentlyContinue'
  try {
    Write-Host 'Fusion: installing for this user (download and install take several minutes)'
    Invoke-WebRequest -UseBasicParsing $FusionUrl -OutFile $fx
    $sig = Get-AuthenticodeSignature -FilePath $fx
    if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'Autodesk') { throw "the installer is not signed by Autodesk ($($sig.Status))" }
    $pr = Start-Process -FilePath $fx -ArgumentList '--quiet' -Wait -PassThru
    $FusionFound = Find-Fusion
    if ($FusionFound) { Write-Host "Fusion: installed $FusionFound (sign in with your Autodesk account when you first open it)" }
    else { Write-Host "WARN: Fusion: the installer ended (exit $($pr.ExitCode)) but Fusion was not found. Install it from autodesk.com, then re-run setup." -ForegroundColor Yellow }
  } catch { Write-Host "WARN: Fusion: not installed ($($_.Exception.Message)). The rest of setup goes on." -ForegroundColor Yellow }
  finally { if (Test-Path -LiteralPath $fx) { Remove-Item -LiteralPath $fx -Force -ErrorAction SilentlyContinue }; $ProgressPreference = $oldPP }
} elseif ($FusionFound) { Write-Host "Fusion: found $FusionFound" }
else { Write-Host 'Fusion: not installed (optional; re-run setup by hand to be asked, or with -InstallFusion)' }
# 5e. What Claude can use here: local.toml [apps] (the hook reads it). fusion = the Fusion360.exe found; other_cad_found =
#     other CAD programs found this run; other_cad = what the owner typed in (kept until typed again; "none" clears it).
Set-LocalSetting 'apps' 'fusion' $FusionFound
Set-LocalSetting 'apps' 'other_cad_found' ($OtherFound -join '; ')
if ($TypedGiven) { Set-LocalSetting 'apps' 'other_cad' ($Typed -join '; ') }
$typedNow = Get-LocalSetting 'apps' 'other_cad'
Write-Host ('Other CAD programs recorded for Claude: ' + $(if ($OtherFound.Count -or $typedNow) { (@($OtherFound) + @($(if ($typedNow) { $typedNow }))) -join '; ' } else { 'none' }))

# 6. WSL half: one clone only. Link this Windows clone into WSL (default ~/projects/handbuilt-cad, or -WslLink, or
#    [paths] wsl_link in local.toml) and run setup.sh through the link. Never clones in WSL. Idempotent: a link that
#    already points here is left as is. Never overwrites: if the path is a real folder/file (an old WSL clone?) or a
#    link to somewhere else, it stops and changes nothing. The Linux venv goes to $UV_PROJECT_ENVIRONMENT
#    (default ~/.venvs/handbuilt-cad), so it never clashes with the Windows .venv. Passes -NoModels -> --no-models,
#    -NoSim -> --no-sim. Skip with -NoWsl. Fails clearly if WSL or the distro is missing.
#    Skills are not copied onto this machine, in Windows or WSL.
if ($NoWsl) { Write-Host "WSL setup: skipped (-NoWsl). Link this clone into WSL and run 'bash setup.sh' there yourself." }
else {
  # Install WSL with the distro when missing (the owner, 2026-12-22). Microsoft's "Install WSL" page: wsl --install runs
  # as administrator and may need a restart; the first start of the distro asks for a Linux user name and password.
  # So: one Windows permission prompt (UAC), the install in its own window, and exit 6 when a restart (or the user
  # name) is still needed. -NoPopup (the automatic re-run) never opens a window: it stops instead.
  if (-not $WslFound) {
    if (-not (Get-Command wsl.exe -ErrorAction SilentlyContinue)) { throw "WSL setup: wsl.exe not found: this Windows is too old for WSL 2 (Windows 10 2004 or later needed). Re-run without part wsl." }
    if ($NoPopup) { throw "WSL setup: WSL with $WslDistro is not set up here. Run handbuilt-cad setup by hand (Desktop shortcut) to install it, or re-run without part wsl." }
    Write-Host "WSL setup: WSL with $WslDistro is not set up. Installing it now: Windows asks once for permission, then $WslDistro opens its own window and asks for a new Linux user name and password. When it shows a prompt, type exit and press Enter." -ForegroundColor Yellow
    try { $pw = Start-Process -FilePath 'wsl.exe' -ArgumentList @('--install', '-d', $WslDistro) -Verb RunAs -Wait -PassThru }
    catch { throw "WSL setup: the install did not start ($($_.Exception.Message)). If you said No at the Windows prompt, re-run setup to try again, or re-run without part wsl." }
    if (-not (Test-WslDistro)) {
      Write-Host "WSL setup: WSL is installed but Windows must restart before $WslDistro can finish (install exit $($pw.ExitCode)). Restart Windows, then double-click 'handbuilt-cad setup' on the Desktop to finish." -ForegroundColor Yellow
      exit 6
    }
  }
  $uid = ''
  try { $uid = ((& wsl.exe -d $WslDistro -e id -u 2>$null) -replace "`0", '' | Select-Object -First 1) } catch { }
  if ("$uid".Trim() -eq '0') {
    Write-Host "WSL setup: $WslDistro has no Linux user of its own yet (it starts as root). Open $WslDistro from the Start menu once, choose a user name and password, type exit, then run handbuilt-cad setup again (Desktop shortcut)." -ForegroundColor Yellow
    exit 6
  }
  $shArgs = @()
  if (-not $inClone) { $shArgs += '--no-hooks' }
  if ($NoModels) { $shArgs += '--no-models' }
  if ($NoSim) { $shArgs += '--no-sim' }   # sim tools (apt, sim venv) install by default; apt runs as root via wsl.exe, no password
  # bash single-quote a value: ' -> '\'' (so paths with spaces, $, quotes or backticks pass through literally)
  $sq = { param($x) "'" + ($x -replace "'", "'\''") + "'" }
  $envPrefix = if ($env:MODELS_DIR) { "MODELS_DIR=`"`$(wslpath -u $(& $sq $env:MODELS_DIR))`" " } else { '' }
  $lc = ''
  foreach ($line in (Get-Content "$Root\local.toml" -ErrorAction SilentlyContinue)) {
    if ($line -match '^\s*\[([^\]]*)\]') { $sec = $Matches[1].Trim(); continue }
    if ($sec -eq 'paths' -and $line -match "^\s*wsl_link\s*=\s*['`"]([^'`"]*)['`"]") { $lc = $Matches[1]; break }
  }
  $link = @($WslLink, $lc, '~/projects/handbuilt-cad') | Where-Object { $_ } | Select-Object -First 1
  # wsl_link / -WslLink must be a Linux path: ~/... or /..., no '..' parts, no control characters, not a Windows path.
  if ($link -notmatch '^(~/|/)[^\x00-\x1f]+$' -or $link -match '(^|/)\.\.(/|$)' -or $link -match '\\' -or $link -match '^/mnt/[a-z]/') {
    throw "WSL setup: wsl_link '$link' is not valid. Use a Linux path such as ~/projects/handbuilt-cad (not a Windows or /mnt path, no '..'). Nothing changed."
  }
  $q = { param($x) if ($x -like '~/*') { '"$HOME"/' + (& $sq $x.Substring(2)) } else { & $sq $x } }
  $cmd = "set -e; t=`$(wslpath -u $(& $sq $Root)); l=$(& $q $link); " +
         "if [ -L `"`$l`" ]; then " +
           "if [ `"`$(readlink -f `"`$l`")`" = `"`$(readlink -f `"`$t`")`" ]; then echo `"WSL setup: link `$l -> `$t (exists, left as is)`"; " +
           "else echo `"WSL setup: STOP: `$l is a link to `$(readlink `"`$l`"), not this clone (`$t). Nothing changed. Fix or remove that link yourself, then re-run.`"; exit 3; fi; " +
         "elif [ -e `"`$l`" ]; then echo `"WSL setup: STOP: `$l is a real folder or file (an old WSL clone?). Nothing changed. Delete it yourself once nothing in it is needed (git holds the repo), then re-run.`"; exit 3; " +
         "else mkdir -p `"`$(dirname `"`$l`")`"; ln -s `"`$t`" `"`$l`"; echo `"WSL setup: linked `$l -> `$t`"; fi; " +
         "export UV_PROJECT_ENVIRONMENT=`"`${UV_PROJECT_ENVIRONMENT:-`$HOME/.venvs/handbuilt-cad}`"; " +
         "cd `"`$l`"; ${envPrefix}bash setup.sh $($shArgs -join ' ')"
  # Sim apt packages as root through wsl.exe (no WSL password needed). Pins and CRLF stripped: pins may not match a newer Ubuntu.
  if (-not $NoSim) {
    $pkgs = (Get-Content "$Root\apt-sim.txt") | ForEach-Object { ($_ -replace "`r", '' -replace '#.*$', '' -replace '=.*$', '').Trim() } | Where-Object { $_ }
    Write-Host "WSL sim apt (as root): $($pkgs -join ' ')"
    & wsl.exe -d $WslDistro -u root -e bash -c "DEBIAN_FRONTEND=noninteractive apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y $($pkgs -join ' ')"
    if ($LASTEXITCODE -ne 0) { throw "WSL sim apt: failed in $WslDistro (exit $LASTEXITCODE). Fix the error above and re-run, or use -NoSim." }
  }
  Write-Host "WSL setup: wsl -d $WslDistro (link $link, setup.sh $($shArgs -join ' '))"
  # Windows PowerShell 5.1 does not escape the double quotes inside $cmd when it builds wsl.exe's command line, so
  # bash got a broken script ("syntax error near unexpected token"). Pass it base64-encoded instead: the encoded
  # text has no quotes or spaces, so it survives 5.1 and 7.x alike. The script is one line, so bash has read all of
  # it before it runs; stdin is then pointed at /dev/null so nothing in setup.sh can read the rest of the pipe.
  $b64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes("exec </dev/null; $cmd"))
  & wsl.exe -d $WslDistro -- bash -lc "echo $b64 | base64 -d | bash"
  if ($LASTEXITCODE -eq 9) { Write-Host 'WAIT: another setup is running in WSL, so the WSL half was not touched. Run setup again when it has finished.' -ForegroundColor Yellow; exit 9 }
  if ($LASTEXITCODE -eq 7) { Write-Host 'WAIT: a CAD job started in WSL while setup ran, so the WSL half was not touched. Run setup again when it has finished.' -ForegroundColor Yellow; exit 7 }
  if ($LASTEXITCODE -ne 0) { throw "WSL setup: failed in $WslDistro (exit $LASTEXITCODE). Fix the error above and re-run, or use -NoWsl." }
  # Part cfd (opt-in, X1 a, 2026-12-22): OpenFOAM from the openfoam.org apt repo and Elmer built from its pinned source,
  # as root through wsl.exe (no WSL password). Both scripts skip what is already installed. Never removed by uninstall.
  if ($Chosen.Contains('cfd')) {
    foreach ($cfdScript in 'of.sh', 'elmer.sh') {
      Write-Host "WSL cfd (as root): sim/scripts/$cfdScript"
      $cfdCmd = "set -e; tr -d '\r' < `"`$(wslpath -u $(& $sq $Root))/sim/scripts/$cfdScript`" | bash"
      $cfdB64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($cfdCmd))
      & wsl.exe -d $WslDistro -u root -- bash -c "echo $cfdB64 | base64 -d | bash"
      if ($LASTEXITCODE -ne 0) { throw "WSL cfd: $cfdScript failed in $WslDistro (exit $LASTEXITCODE). Fix the error above and re-run, or skip part cfd." }
    }
  }
}
# 7. Cursor copy (part cursor): install-plugins.ps1 copies .cursor-plugin, skills and commands to
#    ~/.cursor/plugins/local/handbuilt-cad. It cannot add the claude.ai plugin.
if ($Chosen.Contains('cursor')) {
  & (Join-Path $Root 'install-plugins.ps1')
  if ($LASTEXITCODE) { throw "Cursor copy: install-plugins.ps1 failed (exit $LASTEXITCODE)" }
} else { Write-Host 'Cursor copy: skipped (part cursor not chosen)' }
# 7b. The extra command-line plugin copy (part cleanup). claude.ai sync is the only plugin channel; removed only where
#     the synced copy is already there. Project-scope copies are only reported.
if ($Chosen.Contains('cleanup')) { & (Join-Path $Root 'scripts\retire-cli-copy.ps1') }
else { Write-Host 'command-line plugin copy: left as it is (part cleanup not chosen)' }
# 8. PC setup stamp: records which SETUP-ID this run came from, so the SessionStart check can tell when setup is behind
#    the plugin. Reached only after every step above passed (any failure throws before this). Lives in the folder that
#    uninstall.ps1 already removes (the app-lock folder); no timestamp, so the file is stable.
$idFile = Join-Path $Root 'SETUP-ID'
if (Test-Path -LiteralPath $idFile) {
  New-Item -ItemType Directory -Force $StampDir | Out-Null
  # clone = the toolkit folder (the package home, or a clone); pieces = the parts chosen, the next run's default.
  $stamp = [ordered]@{ owner = 'handbuilt-cad setup'; setup_id = ([IO.File]::ReadAllText($idFile).Trim()); clone = $Root; pieces = @($Chosen); offered = @($PartText.Keys) }
  [IO.File]::WriteAllText($StampFile, ((ConvertTo-Json -InputObject ([pscustomobject]$stamp)) + "`r`n"), (New-Object Text.UTF8Encoding $false))
  Write-Host "setup stamp: $StampFile (setup_id $($stamp.setup_id))"
  # The on/off switch of 2026-12-24 is gone: drop its saved choice, but keep a file that names a Claude settings file it
  # changed, so uninstall can undo that. Setup itself never changes Claude's settings.
  Remove-Item -LiteralPath (Join-Path $StampDir 'auto-update-asked.txt') -Force -ErrorAction SilentlyContinue
  $oldChoice = Join-Path $StampDir 'auto-update.json'
  if ((Test-Path -LiteralPath $oldChoice) -and -not (Select-String -LiteralPath $oldChoice -SimpleMatch 'settings.json' -Quiet)) { Remove-Item -LiteralPath $oldChoice -Force }
}
$null = $Quiet
Write-Host "Optional: setx MODELS_DIR `"$models`"  (setup does not change user env vars)"
} finally { if ($lock) { $lock.ReleaseMutex(); $lock.Dispose() } }
