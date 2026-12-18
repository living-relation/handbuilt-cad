# handbuilt-cad setup for this PC. Safe to re-run. No clone needed (DECISIONS 2026-12-18 no-clone setup): run it from
# the handbuilt-cad plugin copy on this PC (the cad-setup skill or pc-setup.ps1 finds it), from a download, or from a
# clone. Run from anything that is not a git checkout, it copies the package into %LOCALAPPDATA%\handbuilt-cad\package
# (the package home: one fixed folder, so the WSL link and CAD_HOME never point at a folder that changes) and runs
# from there. A clone stays the toolkit folder (the way to change this repo).
#   powershell -NoProfile -ExecutionPolicy Bypass -File setup.ps1 [-WhatIf] [-Pieces a,b] [-Skip a,b] [-NoModels] [-NoVenv] [-NoSim] [-NoWsl] [-WslDistro Ubuntu] [-WslLink <wsl path>] [-FreeCADDir <dir>]
#   Every part is optional: venv, models, wsl, sim, cursor, shortcut, cleanup (-Pieces/-Skip, or a menu on double-click;
#   default: the last choice saved in the setup stamp, else all). -NoModels/-NoVenv/-NoSim/-NoWsl still work (they skip
#   that part). -WhatIf prints the plan and changes nothing.
#   Refuses a first setup on a PC with too little free disk space (-MinFreeGB, default 20), and any run on a PC with a do-not-install marker file
#   (%LOCALAPPDATA%\handbuilt-cad-no-install), so a small PC never gets the CAD toolkit by accident.
#   Also links this clone into WSL (~/projects/handbuilt-cad) and runs the WSL half (setup.sh) there, so this one command
#   does the whole toolkit install. -NoWsl skips it. Chat, Cowork, and Claude Code get skills when the handbuilt-cad
#   plugin is on for the claude.ai account. This script does not add that plugin and does not copy skills onto this machine.
#   -NoPopup / -Quiet are accepted and ignored (there is no popup any more).
param([switch]$NoModels, [switch]$NoVenv, [switch]$NoSim, [switch]$NoWsl, [switch]$NoPopup, [switch]$Quiet, [string]$WslDistro = 'Ubuntu', [string]$WslLink = '', [string]$FreeCADDir = '',
      [string[]]$Pieces, [string[]]$Skip, [switch]$WhatIf, [int]$MinFreeGB = 20, [switch]$NoRelocate, [switch]$UsePackageHome)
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
  wsl      = 'WSL: the link to this toolkit, the Linux Python and CAD libraries, the parts home, CAD_HOME'
  sim      = 'simulation tools in WSL (meshing and solvers, sim venv)'
  cursor   = 'the Cursor copy of the plugin'
  shortcut = 'a Desktop shortcut "handbuilt-cad setup" for later re-runs'
  cleanup  = 'remove the extra command-line plugin copy where the claude.ai copy is already there'
}
$norm = { param($x) @($x | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim().ToLowerInvariant() } | Where-Object { $_ }) }
$fromSaved = $false
if ($Pieces) { $want = & $norm $Pieces }
else {
  $want = @(); if ($oldStamp -and $oldStamp.pieces) { $want = @($oldStamp.pieces | Where-Object { $_ }) }
  $fromSaved = [bool]$want.Count
  if (-not $want.Count) { $want = @('all') }
}
if ($want -contains 'all') { $want = @($PartText.Keys) }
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
Write-Host ("handbuilt-cad setup in $Root" + $(if ($WhatIf) { '  (DRY RUN: nothing will change)' } else { '' }))
Write-Host ("Parts: " + $(if ($Chosen.Count) { $Chosen -join ', ' } else { 'none' }) + $(if ($fromSaved -and -not $interactive) { ' (as chosen last time)' } else { '' }))
if ($WhatIf) {
  foreach ($k in $PartText.Keys) { Write-Host ("  {0} {1,-8} {2}" -f $(if ($Chosen.Contains($k)) { 'WOULD' } else { 'SKIP ' }), $k, $PartText[$k]) }
  if ($inClone) { Write-Host '  WOULD  hooks    pinned gitleaks and the repo hooks (a clone only)' }
  if ($FreeCADDir) { Write-Host "  WOULD  freecad  launcher wrappers into $FreeCADDir (only missing ones)" }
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
  return $missing
}
Write-Host (Get-HandbuiltClaudeAiLine)

# 5. FreeCAD launcher wrappers (only into an existing FreeCAD folder you name; never overwrites)
if ($FreeCADDir) {
  foreach ($b in Get-ChildItem "$Root\sim\freecad\*.bat" -ErrorAction SilentlyContinue) {
    $dst = Join-Path $FreeCADDir $b.Name
    if (Test-Path $dst) { Write-Host "skip $dst (exists)" } else { Copy-Item $b.FullName $dst; Write-Host "added $dst" }
  }
}
# 6. WSL half: one clone only. Link this Windows clone into WSL (default ~/projects/handbuilt-cad, or -WslLink, or
#    [paths] wsl_link in local.toml) and run setup.sh through the link. Never clones in WSL. Idempotent: a link that
#    already points here is left as is. Never overwrites: if the path is a real folder/file (an old WSL clone?) or a
#    link to somewhere else, it stops and changes nothing. The Linux venv goes to $UV_PROJECT_ENVIRONMENT
#    (default ~/.venvs/handbuilt-cad), so it never clashes with the Windows .venv. Passes -NoModels -> --no-models,
#    -NoSim -> --no-sim. Skip with -NoWsl. Fails clearly if WSL or the distro is missing.
#    Skills are not copied onto this machine, in Windows or WSL.
if ($NoWsl) { Write-Host "WSL setup: skipped (-NoWsl). Link this clone into WSL and run 'bash setup.sh' there yourself." }
else {
  if (-not (Get-Command wsl.exe -ErrorAction SilentlyContinue)) { throw "WSL setup: wsl.exe not found. Install WSL ('wsl --install -d $WslDistro'), or re-run with -NoWsl." }
  $distros = (& wsl.exe --list --quiet 2>$null) -replace "`0", '' | ForEach-Object { $_.Trim() } | Where-Object { $_ }
  if ($distros -notcontains $WslDistro) { throw "WSL setup: distro '$WslDistro' not found (have: $($distros -join ', ')). Install it ('wsl --install -d $WslDistro'), pass -WslDistro <name>, or re-run with -NoWsl." }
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
  if ($LASTEXITCODE -ne 0) { throw "WSL setup: failed in $WslDistro (exit $LASTEXITCODE). Fix the error above and re-run, or use -NoWsl." }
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
# 7c. Desktop shortcut (part shortcut): "handbuilt-cad setup" runs pc-setup.ps1 in this toolkit folder, which finds the
#     newest handbuilt-cad on this PC (else downloads it) and runs setup again, with the menu. Replaced each run.
if ($Chosen.Contains('shortcut')) {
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
} else { Write-Host 'shortcut: skipped (part shortcut not chosen)' }
# 8. PC setup stamp: records which SETUP-ID this run came from, so the SessionStart check can tell when setup is behind
#    the plugin. Reached only after every step above passed (any failure throws before this). Lives in the folder that
#    uninstall.ps1 already removes (the app-lock folder); no timestamp, so the file is stable.
$idFile = Join-Path $Root 'SETUP-ID'
if (Test-Path -LiteralPath $idFile) {
  New-Item -ItemType Directory -Force $StampDir | Out-Null
  # clone = the toolkit folder (the package home, or a clone); pieces = the parts chosen, the next run's default.
  $stamp = [ordered]@{ owner = 'handbuilt-cad setup'; setup_id = ([IO.File]::ReadAllText($idFile).Trim()); clone = $Root; pieces = @($Chosen) }
  [IO.File]::WriteAllText($StampFile, ((ConvertTo-Json -InputObject ([pscustomobject]$stamp)) + "`r`n"), (New-Object Text.UTF8Encoding $false))
  Write-Host "setup stamp: $StampFile (setup_id $($stamp.setup_id))"
}
$null = $NoPopup, $Quiet
Write-Host "Optional: setx MODELS_DIR `"$models`"  (setup does not change user env vars)"
