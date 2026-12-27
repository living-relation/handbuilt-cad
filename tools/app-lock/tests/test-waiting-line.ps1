# Waiting line of the app lock. A made-up lock name (test-line) in a temp LOCALAPPDATA; no real lock is touched.
# Usage: powershell -NoProfile -ExecutionPolicy Bypass -File tools/app-lock/tests/test-waiting-line.ps1
$ErrorActionPreference = 'Stop'
$script = Join-Path (Split-Path -Parent $PSScriptRoot) 'app-lock.ps1'
$tmp = Join-Path ([IO.Path]::GetTempPath()) ("line-test-" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $tmp | Out-Null
$realLocal = $env:LOCALAPPDATA
$env:LOCALAPPDATA = $tmp
$fail = 0
$pwsh = @(Get-Command powershell, pwsh -ErrorAction SilentlyContinue | Select-Object -First 1).Source
if (-not $pwsh) { 'FAIL powershell not found'; exit 1 }
$N = 'test-line'
function Run { param([Parameter(ValueFromRemainingArguments = $true)]$A) $ErrorActionPreference = 'Continue'; $o = & $pwsh -NoProfile -ExecutionPolicy Bypass -File $script @A -Name $N 2>&1; @{ code = $LASTEXITCODE; out = ($o -join "`n") } }
function Check([string]$What, $Got, $Want) { if ($Got -eq $Want) { "PASS $What" } else { "FAIL $What (got '$Got', want '$Want')"; $script:fail++ } }
$dir = Join-Path $tmp 'handbuilt-cad'
$lock = Join-Path $dir "$N.lock"
$queue = Join-Path $dir "$N.queue"
function Holder { if (Test-Path $lock) { [string](Get-Content $lock -Raw | ConvertFrom-Json).holder } else { '' } }
function Line { if (Test-Path $queue) { (@((Get-Content $queue -Raw | ConvertFrom-Json).waiting | ForEach-Object { $_.holder }) -join ',') } else { '' } }
# Moves saved times in the line back, as if that much time had passed.
function Age-Queue([string]$Field, [int]$Sec, [string]$Who = '') {
    $j = Get-Content $queue -Raw
    $q = $j | ConvertFrom-Json
    $old = (Get-Date).ToUniversalTime().AddSeconds(-$Sec).ToString('o')
    if ($Field -eq 'turn_started') { $q.turn_started = $old }
    elseif ($Field -eq 'gap_sec') { foreach ($w in @($q.waiting)) { if ($w.holder -eq $Who) { $w.gap_sec = $Sec } } }
    else { foreach ($w in @($q.waiting)) { if ($w.holder -eq $Who) { $w.last_seen = $old } } }
    $q.waiting = @($q.waiting)
    Set-Content $queue (ConvertTo-Json -InputObject $q -Depth 4)
}
try {
    Check 'a made-up name outside test-* is refused' ((Run status -Name 'made-up').code -ne 0) $true
    Check 'free, empty line' (Run status).code 0
    Check 'acquire A' (Run acquire -Holder A -Kind cursor).code 0
    Check 'no line file while nobody waits' (Test-Path $queue) $false

    # A refused acquire joins the line; a retry keeps the place.
    $b = Run acquire -Holder B -Kind remote
    Check 'B refused while A holds' $b.code 2
    Check 'B told its place' ($b.out -like '*number 1 of 1 in line*') $true
    $c = Run acquire -Holder C -Kind remote
    Check 'C refused' $c.code 2
    Check 'C told its place' ($c.out -like '*number 2 of 2 in line*') $true
    Check 'B retry keeps first place' ((Run acquire -Holder B -Kind remote).out -like '*number 1 of 2 in line*') $true
    Check 'line is B,C' (Line) 'B,C'
    $st = Run status
    Check 'status held shows the line' (($st.out -like '*waiting: B (waiting since*') -and ($st.out -like '*C (waiting since*')) $true
    Check 'A renews its own lock' (Run acquire -Holder A -Kind cursor).code 0
    Check 'A checkin still works' (Run checkin -Holder A).code 0

    # Release: only the first in line may take it.
    Check 'release A' (Run release -Holder A).code 0
    $c = Run acquire -Holder C -Kind remote
    Check 'C refused right after release' $c.code 2
    Check 'C told who is first' ($c.out -like '*free, but B is first in line*') $true
    $d = Run acquire -Holder D -Kind remote
    Check 'newcomer D refused too' $d.code 2
    Check 'D joins the back' (Line) 'B,C,D'
    $st = Run status
    Check 'status free exits 0 and names the next' (($st.code -eq 0) -and ($st.out -like '*next_in_line: B*')) $true
    Check 'B takes its turn' (Run acquire -Holder B -Kind remote).code 0
    Check 'B holds' (Holder) 'B'
    Check 'line is C,D' (Line) 'C,D'

    # The first in line does not come: after the turn time the next one gets it.
    Check 'release B' (Run release -Holder B).code 0
    Check 'D refused during C''s turn' (Run acquire -Holder D -Kind remote).code 2
    # C asked twice a few seconds apart, so its turn is the shortest one, 2 minutes.
    Age-Queue 'turn_started' 130
    Check 'D takes it after C''s turn ran out' (Run acquire -Holder D -Kind remote).code 0
    Check 'C lost its place' (Line) ''
    Check 'C joins again at the back' (Run acquire -Holder C -Kind remote).code 2

    # leave, and a place that is not refreshed drops out.
    Check 'E joins' (Run acquire -Holder E -Kind remote).code 2
    Check 'line is C,E' (Line) 'C,E'
    Check 'C leaves' (Run leave -Holder C).code 0
    Check 'line is E' (Line) 'E'
    Check 'leave when not in line is fine' (Run leave -Holder C).code 0
    # A session that looks only now and then: its turn lasts twice its longest gap between tries.
    Age-Queue 'last_seen' 300 'E'
    Check 'E asks again after 5 minutes and keeps its place' ((Run acquire -Holder E -Kind remote).out -like '*number 1 of 1 in line*') $true
    Check 'E''s gap is remembered' ([int](Get-Content $queue -Raw | ConvertFrom-Json).waiting[0].gap_sec -ge 300) $true
    Check 'release D' (Run release -Holder D).code 0
    Age-Queue 'turn_started' 400
    Check 'F refused: E has 10 minutes, 400 s are gone' (Run acquire -Holder F -Kind remote).code 2
    Check 'F leaves' (Run leave -Holder F).code 0
    Check 'E takes it late' (Run acquire -Holder E -Kind remote).code 0
    # A session that asked only once gets 10 minutes; the longest turn is 15.
    Check 'F joins with one try' (Run acquire -Holder F -Kind remote).code 2
    Check 'release E' (Run release -Holder E).code 0
    Age-Queue 'turn_started' 500
    Check 'G refused: F asked once, 500 s of its 600 are gone' (Run acquire -Holder G -Kind remote).code 2
    Check 'G leaves' (Run leave -Holder G).code 0
    Age-Queue 'gap_sec' 5000 'F'
    Age-Queue 'turn_started' 950
    Check 'G takes it: no turn is longer than 15 minutes' (Run acquire -Holder G -Kind remote).code 0
    Check 'release G' (Run release -Holder G).code 0
    # A place that is not refreshed drops out.
    Check 'D holds again' (Run acquire -Holder D -Kind remote).code 0
    Check 'E joins' (Run acquire -Holder E -Kind remote).code 2
    Age-Queue 'last_seen' 2800 'E'
    Check 'release D' (Run release -Holder D).code 0
    Check 'F takes it: E was not refreshed for 45 minutes' (Run acquire -Holder F -Kind remote).code 0
    Check 'release F' (Run release -Holder F).code 0
    Check 'no line file left' (Test-Path $queue) $false

    # A lock taken by the older script (a lock file with no line) is respected, and its release starts a turn late but fairly.
    Set-Content $lock (@{ holder = 'OLD'; kind = 'remote'; repo = ''; started = (Get-Date).ToUniversalTime().ToString('o'); last_checkin = (Get-Date).ToUniversalTime().ToString('o'); files = @(); pinger_pid = 0; parent_pid = 0; computer = 'PC' } | ConvertTo-Json)
    Check 'G refused by an old-style lock' (Run acquire -Holder G -Kind remote).code 2
    Check 'H refused by an old-style lock' (Run acquire -Holder H -Kind remote).code 2
    Remove-Item $lock    # stands in for the older script's release, which knows no line
    Check 'H refused: G is first' (Run acquire -Holder H -Kind remote).code 2
    Check 'G takes it' (Run acquire -Holder G -Kind remote).code 0
    Check 'release G' (Run release -Holder G).code 0
    # A turn noted before an old-style holder jumped in is not counted against the first in line.
    Age-Queue 'turn_started' 500
    Set-Content $lock (@{ holder = 'OLD'; kind = 'remote'; repo = ''; started = (Get-Date).ToUniversalTime().ToString('o'); last_checkin = (Get-Date).ToUniversalTime().ToString('o'); files = @(); pinger_pid = 0; parent_pid = 0; computer = 'PC' } | ConvertTo-Json)
    Check 'I waits behind H' (Run acquire -Holder I -Kind remote).code 2
    Remove-Item $lock
    Check 'I still refused: H gets a fresh turn' (Run acquire -Holder I -Kind remote).code 2
    Check 'H takes it' (Run acquire -Holder H -Kind remote).code 0
    Check 'release H' (Run release -Holder H).code 0

    # -WaitSec keeps trying until the turn comes.
    Check 'I takes it (first in line)' (Run acquire -Holder I -Kind remote).code 0
    $job = Start-Job -ScriptBlock { param($p, $s, $l) $env:LOCALAPPDATA = $l; & $p -NoProfile -ExecutionPolicy Bypass -File $s acquire -Name test-line -Holder J -Kind remote -WaitSec 60 | Out-Null; $LASTEXITCODE } -ArgumentList $pwsh, $script, $tmp
    $tries = 0; while ((Line) -ne 'J' -and $tries -lt 60) { Start-Sleep -Milliseconds 500; $tries++ }
    Check 'J waits in line' (Line) 'J'
    Check 'release I' (Run release -Holder I).code 0
    $code = Receive-Job -Job $job -Wait
    Remove-Job $job
    Check 'J got the lock while waiting' (@($code)[-1]) 0
    Check 'J holds' (Holder) 'J'
    Check 'release J' (Run release -Holder J).code 0

    # A broken line file never blocks the lock.
    Set-Content $queue 'not json'
    Check 'acquire with an unreadable line file' (Run acquire -Holder K -Kind remote).code 0
    Check 'release K' (Run release -Holder K).code 0
    $log = Get-Content (Join-Path $dir "$N-lock.log") -Raw
    foreach ($w in 'WAIT B', 'SKIP C', 'LEAVE C', 'ACQUIRE J') { Check "log has $w" ($log -like "*$w*") $true }
    Check 'real lock files never made' ((Test-Path (Join-Path $dir 'fusion-desktop.lock')) -or (Test-Path (Join-Path $dir 'harness-design.lock'))) $false
} catch {
    "FAIL exception: $($_.Exception.Message)"
    $fail++
} finally {
    $env:LOCALAPPDATA = $realLocal
    Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
if ($fail) { "FAILED: $fail"; exit 1 } else { 'ALL PASS'; exit 0 }
