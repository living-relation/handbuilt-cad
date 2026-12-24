# handbuilt-cad uninstall, Windows half. Removes only what this plugin's setup made for itself, on any PC.
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\uninstall.ps1 [-FreeCADDir <dir>]          preview
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\uninstall.ps1 [-FreeCADDir <dir>] -Apply   remove
# Rule (DECISIONS 2026-12-09): outside software (FreeCAD, Python, uv, WSL packages, ...) is never removed, and
# neither are your files. Windows-side, setup only adds the FreeCAD wrapper .bat files, and only an unchanged copy
# of one (same bytes as sim\freecad\) is removed. The WSL half is scripts/uninstall.sh.
param([string]$FreeCADDir = '', [switch]$Apply)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
if ($Apply) { 'handbuilt-cad uninstall (Windows)' } else { 'handbuilt-cad uninstall (Windows, PREVIEW: nothing will change; add -Apply to remove)' }
'FreeCAD wrapper files added by setup:'
if (-not $FreeCADDir) { $FreeCADDir = $env:FREECAD_DIR }
if (-not $FreeCADDir -and (Test-Path -LiteralPath (Join-Path $Root 'local.toml'))) {   # the FreeCAD folder setup recorded
  $sec = ''
  foreach ($line in Get-Content -LiteralPath (Join-Path $Root 'local.toml')) {
    if ($line -match '^\s*\[([^\]]*)\]') { $sec = $Matches[1].Trim(); continue }
    if ($sec -eq 'paths' -and $line -match "^\s*freecad_dir\s*=\s*['`"]([^'`"]*)['`"]") { $FreeCADDir = $Matches[1]; break }
  }
}
if (-not $FreeCADDir) { '  none checked (pass -FreeCADDir <the FreeCAD folder> if setup added wrappers there)' }
else {
  foreach ($ref in Get-ChildItem (Join-Path $Root 'sim\freecad\*.bat')) {
    $dst = Join-Path $FreeCADDir $ref.Name
    if (-not (Test-Path -LiteralPath $dst)) { continue }
    if ((Get-FileHash -LiteralPath $dst).Hash -ne (Get-FileHash -LiteralPath $ref.FullName).Hash) { "  left alone: $dst (changed since setup copied it)"; continue }
    if ($Apply) { Remove-Item -LiteralPath $dst -Force; "  removed: $dst" } else { "  would remove: $dst" }
  }
}
'Automatic updates (the sentence the on switch added to your Claude settings):'
if (-not (Test-Path -LiteralPath (Join-Path $env:LOCALAPPDATA 'handbuilt-cad\auto-update.json'))) { '  none' }
elseif (-not $Apply) { '  would remove: that one sentence; every other setting stays' }
else {
  $py = @('py', 'python', 'python3') | ForEach-Object { Get-Command $_ -CommandType Application -ErrorAction SilentlyContinue } | Select-Object -First 1
  $ok = $false
  if ($py) { & $py.Source (Join-Path $Root 'hooks\auto_update.py') remove; $ok = ($LASTEXITCODE -eq 0) }
  if (-not $ok) { "  left alone: take the autoMode.allow line starting 'handbuilt-cad automatic updates:' out of ~\.claude\settings.json by hand" }
}
'App lock folder (lock files and logs made by tools\app-lock):'
$lockDir = Join-Path $env:LOCALAPPDATA 'handbuilt-cad'
if (-not (Test-Path -LiteralPath $lockDir)) { '  none' }
elseif (@(Get-ChildItem -LiteralPath $lockDir -Filter '*.lock' -Force).Count -gt 0) { "  left alone: $lockDir (a lock is held; release it first)" }
elseif ($Apply) { Remove-Item -LiteralPath $lockDir -Recurse -Force; "  removed: $lockDir" } else { "  would remove: $lockDir" }
'Never removed (outside software and your files):'
'  FreeCAD and its settings, Python, uv, WSL and its packages, and any other program setup installed or checked for;'
'  this clone, local.toml, the models folder, the parts home, scans and run folders.'
'WSL half: wsl -d <distro> -- bash <clone in WSL>/scripts/uninstall.sh   (add --apply to remove)'
