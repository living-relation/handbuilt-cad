# App locks: one lock per PC, per app, so only one agent drives that desktop app at a time.
# -Name harness-design (the default): the harness.design desktop app. Lock file %LOCALAPPDATA%\handbuilt-cad\harness-design.lock,
#   log harness-design-lock.log beside it. Rule: CAD-RULES.md "App locks".
# -Name fusion-desktop: local Autodesk Fusion Desktop (a script run in the app, or driving or clicking the app).
#   Lock file fusion-desktop.lock, log fusion-desktop-lock.log beside it. Rule: CAD-RULES.md "App locks".
# Each name has its own lock file and mutex; holding one never blocks the other.
# Windows PowerShell 5.1, ASCII only.
#
#   app-lock.ps1 -Name harness-design|fusion-desktop status
#   app-lock.ps1 -Name harness-design|fusion-desktop acquire -Holder <name> -Kind claude-code|cursor|remote [-Repo <repo path>] [-Files a,b] [-StartPinger] [-ParentPid N]
# -Repo is recorded and shown by status. It does not decide who is blocked. One lock per PC still blocks every other session.
#   app-lock.ps1 -Name harness-design|fusion-desktop checkin -Holder <name> [-Files a,b]
#   app-lock.ps1 -Name harness-design|fusion-desktop release -Holder <name>
#   app-lock.ps1 -Name harness-design|fusion-desktop check   [-StaleMinutes 15]     # stale check; never clears on time alone
#   app-lock.ps1 -Name harness-design|fusion-desktop pinger  -Holder <name> -ParentPid N [-IntervalSec 300]
#   app-lock.ps1 -Name harness-design|fusion-desktop leave   -Holder <name>          # step out of the waiting line
#
# Waiting line: an acquire that is refused puts its holder in line (file <name>.queue beside the lock) and each
# retry keeps the place. When the lock comes free, only the first in line may take it, for a time that fits
# how often that session asks: twice its longest gap between tries, at least -TurnSec (default 120) and at most
# -MaxTurnSec (default 900) seconds; a session that asked only once gets -FirstTurnSec (default 600). After
# that it loses its place and the next one gets its own time. A place that is not refreshed for -WaitDropMin
# minutes (default 45) drops out. acquire -WaitSec N keeps trying for N seconds.
# A session with the script from before the line is not held back by it; the lock file itself is unchanged.
# -Name also takes test-<anything>: a made-up lock for trying the script on a PC without touching a real one.
#
# Exit codes: 0 ok / free, 1 held by someone (status/check), 2 refused (held by another holder),
#             3 stale and needs the owner (check), 4 bad usage.
[CmdletBinding()]
param(
    [Parameter(Position = 0)][ValidateSet('status', 'acquire', 'checkin', 'release', 'check', 'pinger', 'leave')][string]$Command = 'status',
    [ValidatePattern('^(harness-design|fusion-desktop|test-[a-z0-9-]{1,40})$')][string]$Name = 'harness-design',
    [string]$Holder,
    [ValidateSet('claude-code', 'cursor', 'remote')][string]$Kind = 'remote',
    [string]$Repo = '',
    [string[]]$Files = @(),
    [switch]$StartPinger,
    [int]$ParentPid = 0,
    [int]$IntervalSec = 300,
    [int]$StaleMinutes = 15,
    [int]$TurnSec = 120,
    [int]$MaxTurnSec = 900,
    [int]$FirstTurnSec = 600,
    [int]$WaitDropMin = 45,
    [int]$WaitSec = 0,
    [switch]$Json
)
$ErrorActionPreference = 'Stop'
# Lock files live outside every repo, in this plugin's own folder under %LOCALAPPDATA%.
$LockDir = Join-Path $env:LOCALAPPDATA 'handbuilt-cad'
if ($Name -eq 'fusion-desktop') {
    $LockPath  = Join-Path $LockDir 'fusion-desktop.lock'
    $LogPath   = Join-Path $LockDir 'fusion-desktop-lock.log'
    $MutexName = 'Local\HandbuiltCadFusionDesktopLock'
} elseif ($Name -eq 'harness-design') {
    $LockPath  = Join-Path $LockDir 'harness-design.lock'
    $LogPath   = Join-Path $LockDir 'harness-design-lock.log'
    $MutexName = 'Local\HandbuiltCadHarnessDesignLock'
} else {
    # A made-up test lock: its own files and mutex, no app behind it.
    $LockPath  = Join-Path $LockDir "$Name.lock"
    $LogPath   = Join-Path $LockDir "$Name-lock.log"
    $MutexName = "Local\HandbuiltCadTestLock-$Name"
}
$QueuePath = Join-Path $LockDir "$Name.queue"
$Self = $MyInvocation.MyCommand.Path
# harness document ids are often passed as one comma-separated string ("rBjB, QjYZ").
if ($Files) {
    $split = New-Object System.Collections.Generic.List[string]
    foreach ($f in @($Files)) {
        foreach ($part in ([string]$f -split ',')) {
            $part = $part.Trim()
            if ($part) { [void]$split.Add($part) }
        }
    }
    $Files = $split.ToArray()
}

function Now { (Get-Date).ToUniversalTime().ToString('o') }
function Write-Log([string]$Msg) {
    if (-not (Test-Path -LiteralPath $LockDir)) { New-Item -ItemType Directory -Path $LockDir -Force | Out-Null }
    Add-Content -LiteralPath $LogPath -Value ("{0} {1}" -f (Get-Date).ToString('yyyy-MM-dd HH:mm:ss zzz'), $Msg) -Encoding ASCII
}
# Named mutex around every read-modify-write, so two agents can't both win acquire.
function Invoke-Locked([scriptblock]$Body) {
    $m = New-Object System.Threading.Mutex($false, $MutexName)
    try {
        try { [void]$m.WaitOne(10000) } catch [System.Threading.AbandonedMutexException] { }
        & $Body
    } finally { try { $m.ReleaseMutex() } catch { }; $m.Dispose() }
}
function Read-Lock {
    if (-not (Test-Path -LiteralPath $LockPath)) { return $null }
    try { return (Get-Content -LiteralPath $LockPath -Raw | ConvertFrom-Json) } catch { return 'corrupt' }
}
function Write-Lock($Obj) {
    if (-not (Test-Path -LiteralPath $LockDir)) { New-Item -ItemType Directory -Path $LockDir -Force | Out-Null }
    $tmp = "$LockPath.tmp"
    Set-Content -LiteralPath $tmp -Value ($Obj | ConvertTo-Json -Depth 4) -Encoding ASCII
    Move-Item -LiteralPath $tmp -Destination $LockPath -Force
}
function Get-AgeMinutes($L) {
    try { return [math]::Round(((Get-Date).ToUniversalTime() - ([datetime]$L.last_checkin).ToUniversalTime()).TotalMinutes, 1) } catch { return 99999 }
}
function Get-AgeSec($Iso) {
    try { return ((Get-Date).ToUniversalTime() - ([datetime]$Iso).ToUniversalTime()).TotalSeconds } catch { return 1e9 }
}
function ConvertTo-Iso($V) { if ($V -is [datetime]) { return $V.ToUniversalTime().ToString('o') }; return [string]$V }
# The waiting line. Read inside Invoke-Locked when it will be written back. An unreadable file counts as an empty line.
# Places not refreshed for $WaitDropMin minutes are left out. @{ turn_holder; turn_started; waiting = ArrayList of @{ holder; kind; since; last_seen } }
function Read-Queue {
    $q = @{ turn_holder = ''; turn_started = ''; waiting = (New-Object System.Collections.ArrayList) }
    if (-not (Test-Path -LiteralPath $QueuePath)) { return $q }
    try {
        $raw = Get-Content -LiteralPath $QueuePath -Raw | ConvertFrom-Json
        foreach ($w in @($raw.waiting)) {
            if (-not $w -or -not $w.holder) { continue }
            $seen = ConvertTo-Iso $w.last_seen
            if ((Get-AgeSec $seen) -gt ($WaitDropMin * 60)) { continue }
            $gap = 0
            try { if ($w.PSObject.Properties['gap_sec'] -and $null -ne $w.gap_sec) { $gap = [int]$w.gap_sec } } catch { $gap = 0 }
            [void]$q.waiting.Add([ordered]@{ holder = [string]$w.holder; kind = [string]$w.kind; since = (ConvertTo-Iso $w.since); last_seen = $seen; gap_sec = $gap })
        }
        if ($raw.turn_holder) { $q.turn_holder = [string]$raw.turn_holder; $q.turn_started = (ConvertTo-Iso $raw.turn_started) }
    } catch { $q.waiting.Clear(); $q.turn_holder = ''; $q.turn_started = '' }
    return $q
}
function Write-Queue($Q) {
    if (-not $Q.waiting.Count) { if (Test-Path -LiteralPath $QueuePath) { Remove-Item -LiteralPath $QueuePath -Force }; return }
    if (-not (Test-Path -LiteralPath $LockDir)) { New-Item -ItemType Directory -Path $LockDir -Force | Out-Null }
    $tmp = "$QueuePath.tmp"
    $obj = [ordered]@{ turn_holder = $Q.turn_holder; turn_started = $Q.turn_started; waiting = @($Q.waiting.ToArray()) }
    Set-Content -LiteralPath $tmp -Value (ConvertTo-Json -InputObject $obj -Depth 4) -Encoding ASCII
    Move-Item -LiteralPath $tmp -Destination $QueuePath -Force
}
function Find-InLine($Q, [string]$Who) {
    for ($i = 0; $i -lt $Q.waiting.Count; $i++) { if ($Q.waiting[$i].holder -eq $Who) { return $i } }
    return -1
}
# Puts the holder at the back of the line, or refreshes its place. Returns its place, counted from 1.
function Join-Line($Q) {
    $i = Find-InLine $Q $Holder
    if ($i -ge 0) {
        # gap_sec: the longest time this session has let pass between two tries. It sets how long its turn lasts.
        $gap = [int][math]::Min(86400, [math]::Round((Get-AgeSec $Q.waiting[$i].last_seen)))
        if ($gap -gt [int]$Q.waiting[$i].gap_sec) { $Q.waiting[$i].gap_sec = $gap }
        $Q.waiting[$i].last_seen = Now; return ($i + 1)
    }
    [void]$Q.waiting.Add([ordered]@{ holder = $Holder; kind = $Kind; since = (Now); last_seen = (Now); gap_sec = 0 })
    Write-Log "WAIT $Holder ($Kind) place $($Q.waiting.Count)"
    return $Q.waiting.Count
}
# How long the first in line has to take a free lock: twice its longest gap between tries, within the limits.
function Get-TurnSec($Entry) {
    $gap = [int]$Entry.gap_sec
    if ($gap -le 0) { return [math]::Max($TurnSec, $FirstTurnSec) }
    return [int][math]::Max($TurnSec, [math]::Min($MaxTurnSec, 2 * $gap))
}
function Remove-FromLine($Q, [string]$Who) { $i = Find-InLine $Q $Who; if ($i -ge 0) { $Q.waiting.RemoveAt($i) } }
# The lock just came free: the first in line gets its turn from now.
function Start-Turn {
    $Q = Read-Queue
    if ($Q.waiting.Count) { $Q.turn_holder = $Q.waiting[0].holder; $Q.turn_started = Now } else { $Q.turn_holder = ''; $Q.turn_started = '' }
    Write-Queue $Q
}
function Get-LineText($Q) { return @($Q.waiting | ForEach-Object { "$($_.holder) (waiting since $($_.since))" }) }
function Test-Pid([int]$P) { if ($P -le 0) { return $false }; return [bool](Get-Process -Id $P -ErrorAction SilentlyContinue) }
function Test-Pinger([int]$P) {
    if (-not (Test-Pid $P)) { return $false }
    # Windows PowerShell has Get-CimInstance. If it is missing, the pid is not treated as our pinger.
    if (-not (Get-Command Get-CimInstance -ErrorAction SilentlyContinue)) { return $false }
    $c = Get-CimInstance Win32_Process -Filter "ProcessId=$P" -ErrorAction SilentlyContinue
    if (-not ($c -and $c.CommandLine -like '*app-lock.ps1*pinger*')) { return $false }
    return ($c.CommandLine -like "*-Name $Name*")
}
# Session process to tie the pinger to: first ancestor named claude / Cursor / Code (else the caller must pass -ParentPid).
function Find-SessionPid {
    $p = $PID
    for ($i = 0; $i -lt 15 -and $p -gt 0; $i++) {
        $c = Get-CimInstance Win32_Process -Filter "ProcessId=$p" -ErrorAction SilentlyContinue
        if (-not $c) { break }
        if ($i -gt 0 -and $c.Name -match '^(claude|Cursor|Code)(\.exe)?$') { return [int]$c.ProcessId }
        $p = [int]$c.ParentProcessId
    }
    return 0
}
function Out-Result($Obj, [int]$Code) {
    if ($Json) { $Obj | ConvertTo-Json -Depth 5 } else { $Obj.GetEnumerator() | ForEach-Object { '{0}: {1}' -f $_.Key, (($_.Value | ForEach-Object { "$_" }) -join ', ') } }
    exit $Code
}
function Need-Holder { if (-not $Holder) { Write-Host 'ERROR: -Holder <name> is required.'; exit 4 } }
# A visible harness.design window title counts as an open editor unless it is only the app name.
# Windows title text is not published (macOS lists windows by harness name). Anything else is treated as a document.
function Test-HarnessDocTitle([string]$Title) {
    if ([string]::IsNullOrWhiteSpace($Title)) { return $false }
    $t = $Title.Trim().ToLowerInvariant()
    foreach ($shell in @('harness.design', 'harness.design desktop', 'harness design')) {
        if ($t -eq $shell) { return $false }
    }
    return $true
}
# @{ Known = $true/$false; Titles = string[] }. Known $false means the probe could not tell (ask the owner).
# Test seam: HBCAD_HARNESS_FAKE_WINDOWS = JSON title list, 'none' (app not running), or 'unknown'.
function Get-HarnessWindowTitles {
    if ($env:HBCAD_HARNESS_FAKE_WINDOWS) {
        $fake = [string]$env:HBCAD_HARNESS_FAKE_WINDOWS
        if ($fake -eq 'none') { return @{ Known = $true; Titles = @() } }
        if ($fake -eq 'unknown') { return @{ Known = $false; Titles = @() } }
        try { return @{ Known = $true; Titles = @($fake | ConvertFrom-Json) } } catch { return @{ Known = $false; Titles = @() } }
    }
    $exe = Join-Path $env:LOCALAPPDATA 'Programs\harness-design-desktop\harness.design.exe'
    $procs = @(Get-Process -Name 'harness.design' -ErrorAction SilentlyContinue)
    if (-not $procs -and (Test-Path -LiteralPath $exe)) {
        $procs = @(Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.Path -and ($_.Path -ieq $exe) })
    }
    if (-not $procs) { return @{ Known = $true; Titles = @() } }
    $pids = @($procs | ForEach-Object { [int]$_.Id })
    try { return @{ Known = $true; Titles = @(Get-HarnessVisibleTitles $pids) } }
    catch {
        $titles = @($procs | ForEach-Object { [string]$_.MainWindowTitle } | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
        if (-not $titles.Count) { return @{ Known = $false; Titles = @() } }
        return @{ Known = $true; Titles = $titles }
    }
}
function Get-HarnessVisibleTitles([int[]]$ProcIds) {
    if (-not ('HbHarnessWindows' -as [type])) {
        Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;
public class HbHarnessWindows {
  public delegate bool EnumProc(IntPtr hWnd, IntPtr lParam);
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc lpEnumFunc, IntPtr lParam);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint processId);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetWindowText(IntPtr hWnd, StringBuilder lpString, int nMaxCount);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
  public static List<string> Titles(int[] pids) {
    var want = new HashSet<int>();
    if (pids != null) { foreach (int p in pids) want.Add(p); }
    var found = new List<string>();
    EnumWindows(delegate(IntPtr h, IntPtr l) {
      uint pid;
      GetWindowThreadProcessId(h, out pid);
      if (!want.Contains((int)pid) || !IsWindowVisible(h)) return true;
      var sb = new StringBuilder(512);
      GetWindowText(h, sb, sb.Capacity);
      found.Add(sb.ToString());
      return true;
    }, IntPtr.Zero);
    return found;
  }
}
'@
    }
    return @([HbHarnessWindows]::Titles($ProcIds))
}
function Get-HarnessStaleReason {
    $info = Get-HarnessWindowTitles
    if (-not $info.Known) { return 'cannot read harness.design windows, cannot confirm no editor is open' }
    $busy = @($info.Titles | Where-Object { Test-HarnessDocTitle $_ })
    if ($busy.Count) { return ("harness.design editor open: " + (($busy | Select-Object -First 3) -join '; ') + " (any window title other than the app name counts as an editor; Windows title text was not confirmed)") }
    return $null
}

# Fusion Desktop: unsaved work cannot be read without driving Fusion, so a stale lock is cleared only when
# Fusion360.exe is not running. Test seam: HBCAD_FUSION_FAKE_RUNNING = yes, no or unknown.
function Get-FusionStaleReason {
    $fake = [string]$env:HBCAD_FUSION_FAKE_RUNNING
    if ($fake -eq 'no') { return $null }
    if ($fake -eq 'yes') { return 'Fusion360.exe is running; unsaved work cannot be checked' }
    if ($fake -eq 'unknown') { return 'cannot read the process list, cannot confirm Fusion is closed' }
    try { $procs = @(Get-Process -Name 'Fusion360' -ErrorAction Stop) }
    catch [Microsoft.PowerShell.Commands.ProcessCommandException] { return $null }
    catch { return 'cannot read the process list, cannot confirm Fusion is closed' }
    if ($procs.Count) { return 'Fusion360.exe is running; unsaved work cannot be checked' }
    return $null
}
function Get-StaleReason {
    if ($Name -eq 'fusion-desktop') { return Get-FusionStaleReason }
    if ($Name -eq 'harness-design') { return Get-HarnessStaleReason }
    return $null
}

switch ($Command) {
    'status' {
        $L = Read-Lock
        $Q = Read-Queue
        if (-not $L) {
            $free = [ordered]@{ state = 'free'; lock = $LockPath }
            if ($Q.waiting.Count) { $free.next_in_line = $Q.waiting[0].holder; $free.waiting = @(Get-LineText $Q) }
            Out-Result $free 0
        }
        if ($L -eq 'corrupt') { Out-Result ([ordered]@{ state = 'corrupt'; lock = $LockPath; next = 'ask the owner' }) 1 }
        $repoShown = ''
        if ($L.PSObject.Properties['repo'] -and $null -ne $L.repo) { $repoShown = [string]$L.repo }
        Out-Result ([ordered]@{ state = 'held'; holder = $L.holder; kind = $L.kind; repo = $repoShown; started = $L.started; last_checkin = $L.last_checkin
            minutes_since_checkin = (Get-AgeMinutes $L); files = @($L.files); pinger_pid = $L.pinger_pid; pinger_alive = (Test-Pinger ([int]$L.pinger_pid)); waiting = @(Get-LineText $Q) }) 1
    }
    'acquire' {
        Need-Holder
        $deadline = (Get-Date).AddSeconds($WaitSec)
        while ($true) {
        $out = Invoke-Locked {
            $L = Read-Lock
            if ($L -eq 'corrupt') { return @{ ok = $false; final = $true; why = 'lock file is unreadable; ask the owner' } }
            $Q = Read-Queue
            # -Repo is informational only. A different repo does not take the lock from another holder.
            if ($L -and $L.holder -ne $Holder) {
                # Held: any turn noted earlier is over (a session with the older script may have taken the lock).
                $Q.turn_holder = ''; $Q.turn_started = ''
                $place = Join-Line $Q
                Write-Queue $Q
                return @{ ok = $false; why = "held by $($L.holder) ($($L.kind)), last check-in $($L.last_checkin). You are number $place of $($Q.waiting.Count) in line; run acquire again every few minutes (at least every $WaitDropMin) to keep your place" }
            }
            if (-not $L) {
                # Free: the first in line has its turn time to take it, then the next one does.
                while ($Q.waiting.Count -and $Q.waiting[0].holder -ne $Holder) {
                    $head = [string]$Q.waiting[0].holder
                    if ($Q.turn_holder -ne $head -or -not $Q.turn_started) { $Q.turn_holder = $head; $Q.turn_started = Now }
                    $allow = Get-TurnSec $Q.waiting[0]
                    $left = [int][math]::Ceiling($allow - (Get-AgeSec $Q.turn_started))
                    if ($left -gt 0) {
                        $place = Join-Line $Q
                        Write-Queue $Q
                        return @{ ok = $false; why = "free, but $head is first in line and has $left more seconds to take it. You are number $place of $($Q.waiting.Count) in line; keep running acquire to keep your place" }
                    }
                    Write-Log "SKIP $head (first in line, did not take the lock within $allow s)"
                    $Q.waiting.RemoveAt(0); $Q.turn_holder = ''; $Q.turn_started = ''
                }
            }
            Remove-FromLine $Q $Holder
            if (-not $L) { $Q.turn_holder = ''; $Q.turn_started = '' }
            Write-Queue $Q
            $repoValue = ''
            if ($Repo) { $repoValue = $Repo }
            elseif ($L -and $L.PSObject.Properties['repo'] -and $null -ne $L.repo) { $repoValue = [string]$L.repo }
            $new = [ordered]@{ holder = $Holder; kind = $Kind; repo = $repoValue; started = $(if ($L) { $L.started } else { Now }); last_checkin = (Now)
                files = @($(if ($Files.Count) { $Files } elseif ($L) { @($L.files) } else { @() })); pinger_pid = $(if ($L) { [int]$L.pinger_pid } else { 0 }); parent_pid = 0; computer = $env:COMPUTERNAME }
            Write-Lock $new
            return @{ ok = $true; renewed = [bool]$L; lock = $new }
        }
        if ($out.ok -or $out.final -or (Get-Date) -ge $deadline) { break }
        Start-Sleep -Seconds 5
        }
        if (-not $out.ok) { Write-Host "REFUSED: $($out.why)"; exit 2 }
        if (-not $out.renewed) { Write-Log "ACQUIRE $Holder ($Kind) files=[$($out.lock.files -join '; ')]" }
        if ($StartPinger -and -not (Test-Pinger ([int]$out.lock.pinger_pid))) {
            if ($Kind -eq 'remote') { Write-Host 'NOTE: remote agents check in themselves; no pinger started.' }
            else {
                $pp = $(if ($ParentPid -gt 0) { $ParentPid } else { Find-SessionPid })
                if ($pp -le 0) { Write-Host 'WARN: no session process found; pass -ParentPid <pid>. No pinger started.' }
                else {
                    $onWindows = ($env:OS -eq 'Windows_NT')
                    $win = $(if ($onWindows) { '-WindowStyle Hidden ' } else { '' })
                    $a = "-NoProfile -ExecutionPolicy Bypass ${win}-File `"$Self`" pinger -Name $Name -Holder `"$Holder`" -ParentPid $pp -IntervalSec $IntervalSec"
                    $hostExe = 'powershell.exe'
                    if (-not $onWindows) { $hostExe = [Diagnostics.Process]::GetCurrentProcess().MainModule.FileName }
                    if ($onWindows) { $p = Start-Process -FilePath $hostExe -ArgumentList $a -WindowStyle Hidden -PassThru }
                    else {
                        # Detach so this PowerShell can exit without waiting for the pinger.
                        $argList = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $Self, 'pinger', '-Name', $Name, '-Holder', $Holder, '-ParentPid', "$pp", '-IntervalSec', "$IntervalSec")
                        $q = ($argList | ForEach-Object { "'" + ($_ -replace "'", "'\''") + "'" }) -join ' '
                        $sh = "setsid -- $hostExe $q < /dev/null > /dev/null 2>&1 & echo `$!"
                        $psi = New-Object System.Diagnostics.ProcessStartInfo
                        $psi.FileName = 'bash'
                        $psi.UseShellExecute = $false
                        $psi.RedirectStandardOutput = $true
                        [void]$psi.ArgumentList.Add('-c')
                        [void]$psi.ArgumentList.Add($sh)
                        $bash = [Diagnostics.Process]::Start($psi)
                        $pidText = $bash.StandardOutput.ReadToEnd()
                        $bash.WaitForExit()
                        $p = [pscustomobject]@{ Id = [int]$pidText.Trim() }
                    }
                    Invoke-Locked { $L = Read-Lock; if ($L -and $L -ne 'corrupt' -and $L.holder -eq $Holder) { $L.pinger_pid = $p.Id; $L.parent_pid = $pp; Write-Lock $L } }
                    Write-Log "PINGER $Holder pid=$($p.Id) parent=$pp"
                }
            }
        }
        & $Self status -Name $Name -Json:$Json; exit 0
    }
    'checkin' {
        Need-Holder
        $ok = Invoke-Locked {
            $L = Read-Lock
            if (-not $L -or $L -eq 'corrupt' -or $L.holder -ne $Holder) { return $false }
            $L.last_checkin = Now
            if ($Files.Count) { $L.files = @($Files) }
            if ($Repo) {
                if ($L.PSObject.Properties['repo']) { $L.repo = $Repo } else { $L | Add-Member -NotePropertyName repo -NotePropertyValue $Repo }
            }
            Write-Lock $L; return $true
        }
        if (-not $ok) { Write-Host "REFUSED: $Holder does not hold the lock (run status)."; exit 2 }
        Write-Host "checked in: $Holder"; exit 0
    }
    'release' {
        Need-Holder
        $L = Invoke-Locked {
            $L = Read-Lock
            if (-not $L -or $L -eq 'corrupt' -or $L.holder -ne $Holder) { return $null }
            Remove-Item -LiteralPath $LockPath -Force; Start-Turn; return $L
        }
        if (-not $L) { Write-Host "REFUSED: $Holder does not hold the lock (run status)."; exit 2 }
        if (Test-Pinger ([int]$L.pinger_pid)) { Stop-Process -Id ([int]$L.pinger_pid) -Force -ErrorAction SilentlyContinue }
        Write-Log "RELEASE $Holder"; Write-Host "released: $Holder"; exit 0
    }
    'leave' {
        Need-Holder
        $was = Invoke-Locked {
            $Q = Read-Queue
            $i = Find-InLine $Q $Holder
            if ($i -lt 0) { return $false }
            $Q.waiting.RemoveAt($i)
            if ($i -eq 0 -and $Q.turn_holder) { if ($Q.waiting.Count) { $Q.turn_holder = $Q.waiting[0].holder; $Q.turn_started = Now } else { $Q.turn_holder = ''; $Q.turn_started = '' } }
            Write-Queue $Q; return $true
        }
        if ($was) { Write-Log "LEAVE $Holder"; Write-Host "left the line: $Holder" } else { Write-Host "not in line: $Holder" }
        exit 0
    }
    'pinger' {
        Need-Holder
        while ($true) {
            Start-Sleep -Seconds $IntervalSec
            if (-not (Test-Pid $ParentPid)) { Write-Log "PINGER-EXIT $Holder (session pid $ParentPid ended; lock left for check)"; exit 0 }
            $held = Invoke-Locked {
                $L = Read-Lock
                if (-not $L -or $L -eq 'corrupt' -or $L.holder -ne $Holder) { return $false }
                $L.last_checkin = Now; Write-Lock $L; return $true
            }
            if (-not $held) { exit 0 }
        }
    }
    'check' {
        $L = Read-Lock
        if (-not $L) { Out-Result ([ordered]@{ state = 'free' }) 0 }
        if ($L -eq 'corrupt') { Out-Result ([ordered]@{ state = 'corrupt'; next = 'ask the owner' }) 3 }
        $age = Get-AgeMinutes $L
        if ($age -lt $StaleMinutes) { Out-Result ([ordered]@{ state = 'held'; holder = $L.holder; minutes_since_checkin = $age }) 1 }
        # Stale by time. Time alone never clears it.
        # harness.design: cloud autosave, unsaved work is not visible; clear only when no editor window is open.
        # fusion-desktop: clear only when Fusion360.exe is not running.
        $why = Get-StaleReason
        if ($why) {
            Write-Log "STALE-FLAG $($L.holder) age=${age}m: $why"
            Out-Result ([ordered]@{ state = 'stale-needs-owner'; holder = $L.holder; minutes_since_checkin = $age; reason = $why; next = 'ask the owner before clearing' }) 3
        }
        $cleared = Invoke-Locked { $C = Read-Lock; if ($C -and $C -ne 'corrupt' -and $C.holder -eq $L.holder -and $C.last_checkin -eq $L.last_checkin) { Remove-Item -LiteralPath $LockPath -Force; Start-Turn; return $true }; return $false }
        if ($cleared) {
            if (Test-Pinger ([int]$L.pinger_pid)) { Stop-Process -Id ([int]$L.pinger_pid) -Force -ErrorAction SilentlyContinue }
            Write-Log "CLEAR $($L.holder) age=${age}m ($(if ($Name -eq 'fusion-desktop') { 'Fusion360.exe not running' } else { 'no harness.design editor open' }))"
            Out-Result ([ordered]@{ state = 'cleared'; holder = $L.holder; minutes_since_checkin = $age }) 0
        }
        Out-Result ([ordered]@{ state = 'held'; holder = $L.holder; note = 'lock changed during check' }) 1
    }
}
