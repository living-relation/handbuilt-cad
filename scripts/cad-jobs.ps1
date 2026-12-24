# Is a CAD job running on this PC? Read-only: it lists, it never stops anything. Windows PowerShell 5.1, ASCII only.
# Setup and CAD builds share the CAD Python environments, so setup must not change them under a running job.
#   powershell -NoProfile -ExecutionPolicy Bypass -File cad-jobs.ps1 [-Root <toolkit folder>] [-WslDistro Ubuntu]
# Windows side: programs that run from the toolkit's .venv. WSL side: scripts/cad-jobs.sh, only when the distro is
# already running (a stopped distro runs no job, and this check never starts it).
# A CAD setup that runs right now counts too: a git pull or a second setup must not change files under it.
# Exit 0: none running. Exit 7: at least one job is running. Exit 8: the WSL side could not be checked. Exit 9: a CAD setup is running.
param([string]$Root = '', [string]$WslDistro = 'Ubuntu')
$ErrorActionPreference = 'Continue'
try {   # setup.ps1 holds this lock; it calls this script itself, and its own lock never stops it
  $lock = New-Object System.Threading.Mutex($false, 'Global\handbuilt-cad-setup')
  try { $free = $lock.WaitOne(0) } catch [System.Threading.AbandonedMutexException] { $free = $true }
  if ($free) { $lock.ReleaseMutex() }
  $lock.Dispose()
} catch { $free = $true }
if (-not $free) { Write-Output 'Another CAD setup is running on this PC.'; exit 9 }
$local = $env:LOCALAPPDATA; if (-not $local) { $local = Join-Path $HOME 'AppData\Local' }
$state = Join-Path $local 'handbuilt-cad'
$roots = @($Root, (Split-Path $PSScriptRoot -Parent), (Join-Path $state 'package'))
try { $roots += [string](Get-Content -LiteralPath (Join-Path $state 'setup-id.json') -Raw -ErrorAction Stop | ConvertFrom-Json).clone } catch { }
$venvs = @($roots | Where-Object { $_ } | ForEach-Object { (Join-Path ($_.TrimEnd('\', '/')) '.venv') + [IO.Path]::DirectorySeparatorChar } | Select-Object -Unique)
$lines = @()
foreach ($p in Get-Process -ErrorAction SilentlyContinue) {
  $exe = $null; try { $exe = [string]$p.Path } catch { }
  if (-not $exe) { continue }
  if (-not @($venvs | Where-Object { $exe.StartsWith($_, [StringComparison]::OrdinalIgnoreCase) }).Count) { continue }
  $cmd = ''
  if (Get-Command Get-CimInstance -ErrorAction SilentlyContinue) {
    try { $cmd = [string](Get-CimInstance Win32_Process -Filter "ProcessId=$($p.Id)" -ErrorAction Stop).CommandLine } catch { }
  }
  if (-not $cmd) { $cmd = $exe }
  $lines += "CAD job running: Windows process $($p.Id): $($cmd.Substring(0, [Math]::Min(200, $cmd.Length)))"
}
$unknown = $false
if (Get-Command wsl.exe -ErrorAction SilentlyContinue) {
  $running = @(& wsl.exe --list --running --quiet 2>$null | ForEach-Object { ([string]$_ -replace "`0", '').Trim() } | Where-Object { $_ })
  if ($running -contains $WslDistro) {
    $sh = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'cad-jobs.sh')) -replace "`r", ''
    $b64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($sh))   # as setup.ps1: 5.1 breaks quotes on the way to wsl.exe
    $out = @(& wsl.exe -d $WslDistro -- bash -c "echo $b64 | base64 -d | bash" 2>$null)
    $rc = $LASTEXITCODE
    if ($rc -eq 7) { $lines += @($out | ForEach-Object { ([string]$_ -replace "`0", '').Trim() } | Where-Object { $_ }) }
    elseif ($rc -ne 0) { $unknown = $true }
  }
}
foreach ($l in $lines) { Write-Output $l }
if ($lines.Count) { exit 7 }
if ($unknown) { Write-Output "Could not check $WslDistro for running CAD jobs."; exit 8 }
Write-Output 'No CAD job is running.'
exit 0
