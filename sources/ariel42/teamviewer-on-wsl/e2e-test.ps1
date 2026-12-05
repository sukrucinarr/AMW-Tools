<#
    teamviewer-on-wsl -- end-to-end self-test (optional).

    Proves the whole thing on a THROWAWAY WSL distribution, from nothing to a
    real incoming TeamViewer connection, then deletes it. Your existing
    distributions are never touched. Run it to see it work, or to produce a
    clean report when opening an issue.

    What it does:
      1. creates a fresh Ubuntu WSL distribution (temporary, its own disk)
      2. runs 1-setup-wsl-desktop.sh + 2-setup-teamviewer.sh inside it
      3. sets a throwaway TeamViewer password (the box is deleted afterwards)
      4. cold-boots it and waits until it is ready, untouched
      5. hands you an ID + password and asks you to connect
      6. confirms what you saw against the box's own logs
      7. deletes the throwaway distribution, always

    This is a PowerShell script on purpose: provisioning a distribution is a
    Windows-host job, and calling wsl.exe from inside WSL is unreliable (its
    interop can drop out). Run it from Windows:

        powershell -ExecutionPolicy Bypass -File .\e2e-test.ps1
        powershell -ExecutionPolicy Bypass -File .\e2e-test.ps1 -Keep

    Requirements: Windows with WSL2, internet, ~2 GB free, a few minutes.
    fix-screen-sharing.sh, 1-setup-wsl-desktop.sh and 2-setup-teamviewer.sh
    must sit next to this file.

    Note: if you already run TeamViewer elsewhere on this Windows host, that's
    fine -- TeamViewer's own port fallback lets the test box register its own ID
    and run alongside it (verified live). The script tells you when this happens.
#>
[CmdletBinding()]
param([switch]$Keep)

$ErrorActionPreference = 'Stop'
# Make wsl.exe emit plain UTF-8 (no UTF-16), so its output is easy to parse.
$env:WSL_UTF8 = '1'
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}
# Capture a COMPLETE transcript to a file next to this script, so the results
# survive even if a live SSH stdout stream drops data mid-run.
try { Start-Transcript -Path (Join-Path $PSScriptRoot 'e2e-transcript.log') -Force | Out-Null } catch {}

$Image    = 'Ubuntu-24.04'
$Distro   = 'tvwsl-e2e'
$TestUser = 'tvuser'
# Complex enough to pass TeamViewer's password validation ([E14] otherwise).
$TestPass = "TvE2E-$([string](Get-Random -Minimum 1000 -Maximum 9999))!"
$ScriptDir = $PSScriptRoot

function Say  ($m) { Write-Host $m }
function Step ($m) { Write-Host "`n=== $m" -ForegroundColor Cyan }
function Ok   ($m) { Write-Host "  ok    $m" -ForegroundColor Green }
function Info ($m) { Write-Host "  ..    $m" }
function Warn ($m) { Write-Host "  WARN  $m" -ForegroundColor Yellow }
# Throw rather than exit, so the finally block always runs and cleans up.
function Die  ($m) { throw $m }

# Run a bash command in the test distro as root, stderr merged into the output.
# ErrorActionPreference is set to Continue locally so a subprocess writing to
# stderr -- curl's progress meter, apt's notices -- does not become a fatal
# exception under the global 'Stop'. Real failures are caught by checking
# results (the gates, the ID), not by subprocess chatter. Passing $cmd straight
# through (no wrapping) keeps commands that contain quotes intact.
function RunRaw ($cmd) {
    $prev = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    # ForEach stringifies each item so merged stderr (which 2>&1 surfaces as error
    # records) becomes plain text instead of rendering as red error blocks.
    try   { & wsl.exe -d $Distro -u root -- bash -c $cmd 2>&1 | ForEach-Object { "$_" } }
    finally { $ErrorActionPreference = $prev }
}
function Dexec ($cmd) { (RunRaw $cmd) | Out-String }

function Distro-Exists {
    (& wsl.exe --list --quiet 2>$null) -split "`n" |
        ForEach-Object { $_.Trim() } | Where-Object { $_ -eq $Distro }
}

# Best-effort teardown. Must never throw -- it runs from the finally block on
# every exit path (success, failure, Die, or Ctrl-C), so a throw here could mask
# the real error or leave the box behind. Retries the unregister a few times.
function Cleanup {
    try {
        if ($Keep) {
            Say ''
            Say "Leaving '$Distro' in place (-Keep). Remove it yourself with:"
            Say "    wsl.exe --unregister $Distro"
            return
        }
        if (-not (Distro-Exists)) { return }
        Step 'Cleaning up'
        for ($n = 1; $n -le 3; $n++) {
            & wsl.exe --terminate  $Distro 2>$null | Out-Null
            & wsl.exe --unregister $Distro 2>$null | Out-Null
            Start-Sleep -Milliseconds 500
            if (-not (Distro-Exists)) { Ok "deleted the throwaway distribution '$Distro'"; return }
        }
        Warn "could not delete '$Distro' automatically."
        Warn "Remove it yourself:  wsl.exe --unregister $Distro"
    } catch {
        Warn "cleanup hit a problem: $($_.Exception.Message)"
        Warn "If '$Distro' still exists, remove it:  wsl.exe --unregister $Distro"
    }
}

# Copy a local .sh into the distro with LF endings and no BOM, so bash accepts
# it even if the repo was cloned on Windows with CRLF.
function Copy-Script ($name) {
    $src = Join-Path $ScriptDir $name
    if (-not (Test-Path $src)) { Die "$name not found next to this script ($ScriptDir)." }
    $text = [IO.File]::ReadAllText($src) -replace "`r`n", "`n"
    $tmp  = New-TemporaryFile
    [IO.File]::WriteAllText($tmp.FullName, $text, (New-Object Text.UTF8Encoding($false)))
    # Backslashes are stripped when passed through wsl.exe; wslpath accepts a
    # forward-slash Windows path, so translate first.
    $win = $tmp.FullName -replace '\\', '/'
    $mnt = (& wsl.exe -d $Distro -u root -- wslpath -a "$win").Trim()
    & wsl.exe -d $Distro -u root -- cp "$mnt" "/root/$name"
    & wsl.exe -d $Distro -u root -- chmod +x "/root/$name"
    Remove-Item $tmp.FullName -Force
}

$failed = $false
try {
    # --- preflight ----------------------------------------------------------
    Step 'Checks'
    if (-not (Get-Command wsl.exe -ErrorAction SilentlyContinue)) { Die 'wsl.exe not found. Is WSL2 installed?' }
    foreach ($s in 'fix-screen-sharing.sh','1-setup-wsl-desktop.sh','2-setup-teamviewer.sh') {
        if (-not (Test-Path (Join-Path $ScriptDir $s))) { Die "$s must be next to this script ($ScriptDir)." }
    }
    if (Distro-Exists) { Die "a distribution named '$Distro' already exists. Remove it: wsl.exe --unregister $Distro" }

    # Note (not a blocker) if another running distribution already has TeamViewer
    # active: TeamViewer falls back to the next port (5940, 5941, ...) on its own,
    # so this is expected to still register its own ID and work alongside it --
    # verified live with two WSL distros running TeamViewer simultaneously. Only
    # running distros are checked, so this boots nothing and only reads status.
    $running = (& wsl.exe --list --running --quiet 2>$null) -split "`n" |
        ForEach-Object { $_.Trim() } | Where-Object { $_ -and $_ -ne $Distro }
    $otherTvRunning = $false
    foreach ($d in $running) {
        $tv = (& wsl.exe -d $d -u root -- bash -c 'systemctl is-active teamviewerd 2>/dev/null' 2>$null | Out-String).Trim()
        if ($tv -eq 'active') {
            $otherTvRunning = $true
            Say ''
            Info "TeamViewer is already running in your '$d' distribution."
            Say "  TeamViewer's own port fallback is expected to let this test register"
            Say "  its own ID and run alongside it -- continuing. If the test box never"
            Say "  gets an ID, stop the other TeamViewer first and re-run:"
            Say "    wsl -d $d -u root -- systemctl stop teamviewerd"
            Say "    # ... run this test ..."
            Say "    wsl -d $d -u root -- systemctl start teamviewerd"
        }
    }
    if ($otherTvRunning) { Ok 'wsl.exe present, scripts found (another TeamViewer is running elsewhere -- continuing)' }
    else                 { Ok 'wsl.exe present, scripts found, no other TeamViewer running' }

    Say ''
    Say "  This downloads and installs a fresh Ubuntu desktop + TeamViewer into a"
    Say "  THROWAWAY distribution ('$Distro'), then deletes it. A few minutes and"
    Say "  ~2 GB. Your existing distributions are not touched."
    Say '  Ctrl-C within 8 seconds to cancel.'
    Start-Sleep -Seconds 8

    # --- provision ----------------------------------------------------------
    Step "Creating the throwaway distribution ($Image)"
    & wsl.exe --install -d $Image --name $Distro --no-launch
    if (-not (Distro-Exists)) { Die "could not create the distribution. Is '$Image' available? (wsl.exe --list --online)" }
    Ok "created '$Distro'"

    Step 'Preparing it (user, systemd)'
    $prep = @"
set -e
id $TestUser >/dev/null 2>&1 || useradd -m -s /bin/bash -G sudo $TestUser
printf '%s\n' '[boot]' 'systemd=true' '' '[user]' 'default=$TestUser' > /etc/wsl.conf
echo prepared
"@ -replace "`r`n", "`n"
    RunRaw $prep | Out-Null
    & wsl.exe --terminate $Distro | Out-Null   # restart so systemd is PID 1
    Start-Sleep -Seconds 3
    if ((Dexec 'ps -p 1 -o comm=').Trim() -ne 'systemd') { Die 'systemd did not come up in the test distro.' }
    Ok 'systemd is running'

    Step 'Copying the scripts in'
    Copy-Script 'fix-screen-sharing.sh'
    Copy-Script '1-setup-wsl-desktop.sh'
    Copy-Script '2-setup-teamviewer.sh'
    Ok 'scripts copied'

    # --- run the real scripts, in the documented order ---------------------
    # No logic lives here: this runs 1-setup-wsl-desktop.sh then
    # 2-setup-teamviewer.sh exactly as a user would, and everything they do
    # (the fix, the desktop, TeamViewer, its config) lives in those scripts.
    # Script 2 asks before accepting the EULA; -y is the non-interactive answer
    # a user would give with the same flag.
    Step 'Running 1-setup-wsl-desktop.sh (the WSL desktop and the fix)'
    Say '  (installs a desktop -- the slow part)'
    RunRaw "cd /root && ./1-setup-wsl-desktop.sh" |
        Select-Object -Last 12 | ForEach-Object { "  $_" }

    Step 'Running 2-setup-teamviewer.sh -y (TeamViewer on top; -y accepts the EULA)'
    $tvOut = RunRaw "cd /root && ./2-setup-teamviewer.sh -y"
    $tvOut | Select-Object -Last 20 | ForEach-Object { "  $_" }
    # Capture the random password script 2 just set and printed, so the connect
    # prompt below can hand it to the human. Fall back to $TestPass only if the
    # parse fails (e.g. a password was already set from a previous partial run).
    $parsedPass = ($tvOut | Select-String -Pattern 'Password:\s+(\S+)' |
        ForEach-Object { $_.Matches[0].Groups[1].Value } |
        Where-Object { $_ -and $_ -notmatch '^\(already|NOT$' } |
        Select-Object -First 1)
    if ($parsedPass) {
        $TestPass = $parsedPass
        Ok "script 2 set a random password: $TestPass"
    } else {
        Info "could not parse the password from script 2 output -- setting $TestPass by hand"
        Dexec "systemctl is-active teamviewerd >/dev/null 2>&1 || systemctl start teamviewerd; sleep 3; teamviewer passwd '$TestPass'" | Out-Null
    }

    # --- idempotency: uninstall (with --purge), then reinstall -----------------
    # Everything the scripts add (MOTD lines, launch-desktop, configs, the
    # remount unit, AND the desktop packages) must come OFF cleanly on
    # --uninstall --purge and back ON on reinstall, while the TeamViewer ID is
    # preserved. Done here on a throwaway on purpose.
    Step 'Idempotency: uninstall --purge then reinstall, verifying every managed file toggles'
    $managed = @(
        '/etc/systemd/system/x11-unix-rw.service',
        '/usr/local/bin/launch-desktop',
        '/etc/update-motd.d/98-wsl-desktop',
        '/etc/update-motd.d/99-teamviewer-id',
        '/etc/lightdm/lightdm.conf.d/10-wsl-display.conf',
        '/etc/lightdm/lightdm.conf.d/50-wsl-autologin.conf',
        '/etc/X11/xorg.conf.d/10-wsl-dummy.conf',
        '/etc/X11/Xsession.d/00-wsl-force-x11'
    )
    # Capture the ID before uninstall. Retry: the freshly-installed daemon may take
    # a few seconds to register and write it (both to global.conf and 'info').
    $idBefore = ''
    for ($k = 0; $k -lt 15 -and -not $idBefore; $k++) {
        $idBefore = (Dexec "grep -aiE 'ClientID' /etc/teamviewer/global.conf 2>/dev/null | grep -oE '[0-9]{6,12}' | head -1").Trim()
        if (-not $idBefore) { $idBefore = (Dexec "teamviewer info 2>/dev/null | sed 's/\x1b\[[0-9;]*m//g' | grep -i 'TeamViewer ID' | grep -oE '[0-9]{6,12}' | head -1").Trim() }
        if (-not $idBefore) { Start-Sleep -Seconds 3 }
    }
    if ($idBefore) { Info "ID before uninstall: $idBefore" } else { Info 'ID not yet registered before uninstall -- ID comparison will be skipped' }

    RunRaw "cd /root && ./1-setup-wsl-desktop.sh --uninstall --purge" | Select-Object -Last 8 | ForEach-Object { "  $_" }
    $stillThere = @()
    foreach ($f in $managed) { if ((Dexec "test -e '$f' && echo yes || echo no").Trim() -ne 'no') { $stillThere += $f } }
    if ($stillThere.Count -eq 0) { Ok 'uninstall removed every managed file (MOTD, launch-desktop, configs, remount unit)' }
    else { Warn ('uninstall LEFT BEHIND: ' + ($stillThere -join ', ')) }
    # With --purge the desktop packages themselves must be gone, and the
    # leftover-session false-positive must not fire on the next install.
    $xfceGone = (Dexec "dpkg -s xfce4-session >/dev/null 2>&1 && echo no || echo yes").Trim()
    $lightdmGone = (Dexec "dpkg -s lightdm >/dev/null 2>&1 && echo no || echo yes").Trim()
    if ($xfceGone -eq 'yes' -and $lightdmGone -eq 'yes') { Ok 'uninstall --purge removed the desktop packages' }
    else { Warn "uninstall --purge left packages behind (xfce4-session gone=$xfceGone, lightdm gone=$lightdmGone)" }
    $pkKept = (Dexec "grep -aq 'PK =' /etc/teamviewer/global.conf 2>/dev/null && echo yes || echo no").Trim()
    if ($pkKept -eq 'yes') { Info 'global.conf identity survived the purge' }
    else { Info 'apt purge removed global.conf -- the ID is reclaimed on re-registration if the machine allows; the authoritative check is the ID comparison after the cold boot' }

    # Reinstall from a clean slate: desktop first (script 2 now refuses if the
    # desktop is not ready -- that is the whole point of the new flow), then TV.
    RunRaw "cd /root && ./1-setup-wsl-desktop.sh" | Select-Object -Last 6 | ForEach-Object { "  $_" }
    $tvOut2 = RunRaw "cd /root && ./2-setup-teamviewer.sh -y"
    $tvOut2 | Select-Object -Last 12 | ForEach-Object { "  $_" }
    $parsedPass2 = ($tvOut2 | Select-String -Pattern 'Password:\s+(\S+)' |
        ForEach-Object { $_.Matches[0].Groups[1].Value } |
        Where-Object { $_ -and $_ -notmatch '^\(already|NOT$' } |
        Select-Object -First 1)
    if ($parsedPass2) { $TestPass = $parsedPass2; Ok "reinstall set a fresh password: $TestPass" }
    else {
        Info "reinstall did not print a new password -- setting $TestPass by hand"
        Dexec "systemctl is-active teamviewerd >/dev/null 2>&1 || systemctl start teamviewerd; sleep 3; teamviewer passwd '$TestPass'" | Out-Null
    }
    $missing = @()
    foreach ($f in $managed) { if ((Dexec "test -e '$f' && echo yes || echo no").Trim() -ne 'yes') { $missing += $f } }
    if ($missing.Count -eq 0) { Ok 'reinstall recreated every managed file' }
    else { Warn ('reinstall DID NOT recreate: ' + ($missing -join ', ')) }
    $xfceBack = (Dexec "dpkg -s xfce4-session >/dev/null 2>&1 && echo yes || echo no").Trim()
    if ($xfceBack -eq 'yes') { Ok 'reinstall put the desktop packages back (no false-positive skip)' }
    else { Warn 'reinstall DID NOT reinstall the desktop -- desktop_installed() may still be lying' }

    # --- cold boot and wait -------------------------------------------------
    Step 'Cold-booting and waiting until ready (untouched)'
    & wsl.exe --terminate $Distro | Out-Null
    Start-Sleep -Seconds 3
    # Hold the distro up while we poll and while you connect.
    Start-Process -FilePath wsl.exe `
        -ArgumentList '-d', $Distro, '-u', 'root', '--', 'sleep', '3600' `
        -WindowStyle Hidden | Out-Null

    $TvId = ''
    $gui  = 'no'
    for ($i = 0; $i -lt 40; $i++) {
        $gui = (Dexec 'pgrep -x TeamViewer >/dev/null && echo yes || echo no').Trim()
        $TvId = (Dexec "teamviewer info 2>/dev/null | sed 's/\x1b\[[0-9;]*m//g' | grep -i 'TeamViewer ID' | grep -oE '[0-9]{6,}'").Trim()
        if ($gui -eq 'yes' -and $TvId) { break }
        Start-Sleep -Seconds 6
    }

    $gates = (Dexec "/root/1-setup-wsl-desktop.sh --verify 2>/dev/null | grep -cE 'ok +GATE [0-9]'").Trim()
    Say ''
    Info "verify gates passing: $gates/7"
    Info "TeamViewer GUI: $(if ($gui -eq 'yes') {'running'} else {'NOT running'})"

    # The ID should appear in the CLI welcome banner too (pam_motd runs run-parts
    # over /etc/update-motd.d). Non-fatal: it is a convenience, not the fix.
    $banner = Dexec "run-parts /etc/update-motd.d/ 2>/dev/null"
    if ($banner -match 'TeamViewer ID:\s*\d{6,}') { Info 'CLI welcome banner: TeamViewer ID line present' }
    else                                          { Warn 'CLI welcome banner: TeamViewer ID line MISSING' }

    if (-not $TvId) {
        Warn 'the test box did not register a TeamViewer ID.'
        Warn 'TeamViewer usually falls back cleanly onto the next port when another'
        Warn 'instance already holds 5939, so this is unexpected -- check network'
        Warn 'connectivity, or close any other TeamViewer on this host and re-run.'
        Die  'cannot continue without an ID.'
    }
    Ok 'the box is up and registered, with no interaction'

    if ($idBefore -and $TvId) {
        if ($TvId -eq $idBefore) { Ok "TeamViewer ID preserved across uninstall/reinstall: $TvId" }
        else { Warn "TeamViewer ID CHANGED across uninstall/reinstall: was $idBefore, now $TvId" }
    }

    # --- local desktop launcher (launch-desktop) ---------------------------
    # Objective test: does 'launch-desktop' bring up a SEPARATE desktop session
    # (Xephyr + a window manager on a nested display)? That part is verifiable
    # here. Whether the window actually appears on Windows needs WSLg on an
    # interactive session, so it is only meaningful when a human runs this e2e --
    # a "no" is a warning, never a failure.
    Step 'Testing the local desktop launcher (launch-desktop)'
    Dexec "sudo -u $TestUser -H bash -lc 'setsid launch-desktop >/tmp/launch-desktop.out 2>&1 </dev/null & disown'" | Out-Null
    Start-Sleep -Seconds 12
    $ldDisp   = (Dexec "grep -oE 'display :[0-9]+' /tmp/launch-desktop.out 2>/dev/null | grep -oE '[0-9]+' | head -1").Trim()
    $ldXephyr = (Dexec "pgrep -x Xephyr >/dev/null && echo yes || echo no").Trim()
    $ldWm     = 'no'
    if ($ldDisp) {
        $ldWm = (Dexec "sudo -u $TestUser env DISPLAY=:$ldDisp xprop -root _NET_SUPPORTING_WM_CHECK 2>/dev/null | grep -q 'window id' && echo yes || echo no").Trim()
    }
    if ($ldXephyr -eq 'yes' -and $ldWm -eq 'yes') {
        Ok "launch-desktop brought up a separate desktop session on :$ldDisp (Xephyr + window manager)"
    } else {
        Warn "launch-desktop did not come up (Xephyr=$ldXephyr, WM=$ldWm) -- expected on a headless/pre-login or non-interactive run"
    }
    $sawLocal = Read-Host '  Did a SECOND desktop window appear on Windows? [y/n]'
    if ($sawLocal -match '^[yY]') { Ok 'confirmed: the local desktop window is visible on Windows' }
    else { Info 'no local window seen -- fine on an automated/headless run, not a failure' }
    # Tear down only the nested server; killing Xephyr collapses its session and
    # leaves the headless :2 desktop (what TeamViewer shares) untouched.
    Dexec "pkill -x Xephyr 2>/dev/null; true" | Out-Null

    # --- the connection -----------------------------------------------------
    Step 'Connect now'
    Say ''
    Say '  From another device''s TeamViewer client, connect to:'
    Say ''
    Say "      ID:        $TvId"
    Say "      Password:  $TestPass"
    Say ''
    Say '  (Throwaway credentials for this box only; it is deleted at the end.)'
    Say ''
    Read-Host '  Press Enter once you have connected (or given up)'
    $answer = Read-Host '  Did you see and control the Ubuntu (XFCE) desktop? [y/n]'

    # --- confirm against the logs ------------------------------------------
    Step "Checking the box's logs"
    # Both the successful grab and the screen-sharing refusal are logged by
    # TeamViewer_Desktop, which runs as the desktop user -- so both land in the
    # USER desktop log, not the daemon log under /var/log/teamviewer15. Grepping
    # the daemon log makes the refusal count read 0 even when the bug IS present.
    $dlog = "/home/$TestUser/.local/share/teamviewer15/logfiles/TeamViewer15_Logfile.log"
    $grabbed = [int]((Dexec "grep -c 'grab succeeded' '$dlog' 2>/dev/null").Trim() -replace '\D','')
    $refusal = [int]((Dexec "grep -c 'is not (yet) able to run' '$dlog' 2>/dev/null").Trim() -replace '\D','')

    Say ''
    if ($answer -match '^[yY]') {
        if ($grabbed -gt 0) {
            Ok "CONFIRMED: you saw the desktop, and the logs show $grabbed successful"
            Ok "screen grab(s) with $refusal screen-sharing refusals. TeamViewer on WSL works."
        } else {
            Warn 'you saw the desktop, but the log did not record a screen grab where'
            Warn 'expected. Probably fine -- mention this if you report anything.'
        }
    } else {
        Say '  It did not work for you. Here is what the box logged, for a bug report:'
        Say ''
        Say "  -- screen-sharing refusals (the bug this repo fixes): $refusal"
        Say "  -- successful screen grabs: $grabbed"
        Say ''
        Say '  Last lines of the TeamViewer desktop log:'
        (Dexec "tail -25 '$dlog' 2>/dev/null") -split "`n" | ForEach-Object { "    $_" }
        Say ''
        Say '  Gate check:'
        (Dexec "/root/1-setup-wsl-desktop.sh --verify 2>/dev/null | grep -E 'GATE|FAIL'") -split "`n" | ForEach-Object { "    $_" }
        Say ''
        Say '  Please open an issue with the above, plus your Windows build and'
        Say '  wsl.exe --version, and whether TeamViewer runs elsewhere on this host.'
    }
}
catch {
    # Any failure anywhere above lands here; the finally still runs cleanup.
    $failed = $true
    Write-Host "`nerror: $($_.Exception.Message)" -ForegroundColor Red
}
finally {
    # Always deletes the throwaway box (unless -Keep), on success or failure.
    Cleanup
    try { Stop-Transcript | Out-Null } catch {}
}

if ($failed) { exit 1 }
