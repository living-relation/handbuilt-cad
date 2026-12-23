<#
Start a long WSL CAD job detached on Windows, so it survives the caller (a tool session that kills its
children after about 70 s). Output goes to a run folder on the Windows drive, so a device folder tool can read job.log.

  powershell -NoProfile -File tools\launch_job.ps1 -Job carriage-check -RunsHome C:\somewhere\runs -MoveTo C:\models\x bash /path/job.sh

-Job       job name (letters, digits, - and _).
-RunsHome  Windows folder for run folders (default $env:HBCAD_RUNS_HOME, else %USERPROFILE%\cad-runs). It must not be in a git repo.
-MoveTo    optional Windows folder; finished files in the run's out\ are copied there, hash-checked, then the run folder is deleted.
-Distro    optional WSL distro name (default: the default distro).  -User  optional WSL user.
-Weight    light (default, runs beside other light jobs) or heavy (runs alone). -RamGb  memory the job needs. -Threads  ask for at most N. -Wait  seconds to wait for room.
The runner sizes threads from the computer's free cores and memory and keeps a reserve for Windows (tools/job_budget.py); it never changes WSL limits.
Everything after the named options is the command (do not write --; PowerShell reads it as a parameter), run inside the run folder.
Prints the run folder and the job.log path, then returns at once. Poll job.log and status.json.
#>
[CmdletBinding(PositionalBinding=$false)]
param(
  [Parameter(Mandatory)][ValidatePattern('^[A-Za-z0-9_-]+$')][string]$Job,
  [string]$RunsHome = $(if ($env:HBCAD_RUNS_HOME) { $env:HBCAD_RUNS_HOME } else { Join-Path $env:USERPROFILE 'cad-runs' }),
  [string]$MoveTo = '',
  [string]$Distro = '',
  [string]$User = '',
  [ValidateSet('light','heavy')][string]$Weight = 'light',
  [double]$RamGb = 0,
  [int]$Threads = 0,
  [int]$Wait = 1800,
  [Parameter(ValueFromRemainingArguments)][string[]]$Command
)
$ErrorActionPreference = 'Stop'
function ToWsl([string]$p) {
  $full = [IO.Path]::GetFullPath($p)
  if ($full -match '^([A-Za-z]):\\(.*)$') { return '/mnt/' + $Matches[1].ToLower() + '/' + ($Matches[2] -replace '\\', '/') }
  throw "not a drive path: $p"
}
if ($Command -and $Command[0] -eq '--') { $Command = $Command[1..($Command.Count - 1)] }
if (-not $Command) { throw 'give a command after --' }
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$runDirWin = Join-Path $RunsHome "$Job-$stamp"
$sh = ToWsl (Join-Path $PSScriptRoot 'job_run.sh')
$q = { param($s) "'" + ($s -replace "'", "'\''") + "'" }
$parts = @('env', ("HBCAD_RUNS_HOME=" + (& $q (ToWsl $RunsHome))), 'bash', (& $q $sh), $Job, $stamp)
if ($MoveTo) { $parts += @('--move-to', (& $q (ToWsl $MoveTo))) }
$parts += @('--weight', $Weight, '--wait', $Wait)
if ($RamGb -gt 0) { $parts += @('--ram-gb', $RamGb) }
if ($Threads -gt 0) { $parts += @('--threads', $Threads) }
$parts += '--'
$parts += ($Command | ForEach-Object { & $q $_ })
$inner = $parts -join ' '
$wsl = 'wsl.exe'
if ($Distro) { $wsl += " -d $Distro" }
if ($User) { $wsl += " -u $User" }
$line = "$wsl -e bash -c `"$($inner -replace '"','\"')`""
# ShowWindow 0: no terminal window stays on the user's screen while the job runs (DECISIONS 2026-12-23).
$hidden = New-CimInstance -ClassName Win32_ProcessStartup -Property @{ ShowWindow = [uint16]0 } -ClientOnly
$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $line; ProcessStartupInformation = $hidden }
if ($r.ReturnValue -ne 0) { throw "Win32_Process.Create failed: $($r.ReturnValue)" }
"run_dir=$runDirWin"
"log=$(Join-Path $runDirWin 'job.log')"
"pid=$($r.ProcessId)"
