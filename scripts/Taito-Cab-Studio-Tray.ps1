#requires -Version 5.1
param(
    [int]$Port = 8765
)

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$ProjectDir = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$SrcDir = Join-Path $ProjectDir "src"
$LogDir = Join-Path $env:LOCALAPPDATA "TaitoControllerAdapter\Logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$LogPath = Join-Path $LogDir "studio.log"
$BaseUrl = "http://127.0.0.1:$Port"

# Single-instance mutex so clicking the app icon twice just opens the Studio window
$CreatedNew = $false
$Mutex = New-Object System.Threading.Mutex($true, "Local\TaitoCabStudioTray", [ref]$CreatedNew)
if (-not $CreatedNew) {
    try {
        Invoke-RestMethod -Method Post -Uri "$BaseUrl/api/app/open-window" -Body "{}" -ContentType "application/json" -TimeoutSec 2 | Out-Null
    } catch {}
    return
}

# Resolve pythonw.exe / python.exe
$PythonExe = $null
foreach ($cmdName in @("pythonw.exe", "pythonw", "pyw.exe", "python.exe", "python")) {
    $cmd = Get-Command $cmdName -ErrorAction SilentlyContinue
    if ($cmd) { $PythonExe = $cmd.Source; break }
}
if (-not $PythonExe) {
    [System.Windows.Forms.MessageBox]::Show("Python 3.11+ was not found on PATH.", "Taito Cab Studio") | Out-Null
    return
}

$env:PYTHONPATH = if ($env:PYTHONPATH) { "$SrcDir;$env:PYTHONPATH" } else { $SrcDir }
$env:PYTHONUNBUFFERED = "1"

$BackendProc = $null
$ServerAlive = $false
try {
    $null = Invoke-RestMethod -Method Get -Uri "$BaseUrl/api/app/info" -TimeoutSec 1
    $ServerAlive = $true
} catch {}

if (-not $ServerAlive) {
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $PythonExe
    $psi.Arguments = "-m densha_shinkansen headless --gui-port $Port"
    $psi.WorkingDirectory = $ProjectDir
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $BackendProc = [System.Diagnostics.Process]::Start($psi)

    for ($i = 0; $i -lt 25; $i++) {
        Start-Sleep -Milliseconds 200
        try {
            $null = Invoke-RestMethod -Method Get -Uri "$BaseUrl/api/app/info" -TimeoutSec 1
            $ServerAlive = $true
            break
        } catch {}
    }
}

# Load or generate tray icon
$IcoPath = Join-Path $LogDir "studio.ico"
if (-not (Test-Path $IcoPath)) {
    try {
        & $PythonExe (Join-Path $ProjectDir "scripts\generate_app_icon.py") --ico $IcoPath 2>$null
    } catch {}
}

$NotifyIcon = New-Object System.Windows.Forms.NotifyIcon
$NotifyIcon.Text = "Taito Cab Studio"
if (Test-Path $IcoPath) {
    $NotifyIcon.Icon = New-Object System.Drawing.Icon($IcoPath)
} else {
    $NotifyIcon.Icon = [System.Drawing.SystemIcons]::Application
}
$NotifyIcon.Visible = $true

$ContextMenu = New-Object System.Windows.Forms.ContextMenuStrip
$ItemStatus = $ContextMenu.Items.Add("● Taito Cab Studio · Starting...")
$ItemStatus.Enabled = $false
$null = $ContextMenu.Items.Add("-")
$ItemOpen = $ContextMenu.Items.Add("Open Taito Cab Studio Window")
$ItemBridge = $ContextMenu.Items.Add("Start Controller Bridge")
$ItemCopyUrl = $ContextMenu.Items.Add("Copy Studio URL")
$null = $ContextMenu.Items.Add("-")
$ItemUpdates = $ContextMenu.Items.Add("Check for Updates...")
$ItemLogs = $ContextMenu.Items.Add("View Logs...")
$ItemQuit = $ContextMenu.Items.Add("Quit Taito Cab Studio")
$NotifyIcon.ContextMenuStrip = $ContextMenu

$Script:BridgeRunning = $false
$Script:ShareUrl = $BaseUrl

function Open-StudioAppWindow {
    try {
        Invoke-RestMethod -Method Post -Uri "$BaseUrl/api/app/open-window" -Body "{}" -ContentType "application/json" -TimeoutSec 2 | Out-Null
    } catch {
        Start-Process $BaseUrl
    }
}

$ItemOpen.Add_Click({ Open-StudioAppWindow })
$NotifyIcon.Add_DoubleClick({ Open-StudioAppWindow })

$ItemBridge.Add_Click({
    $ep = if ($Script:BridgeRunning) { "/api/stop" } else { "/api/start" }
    $body = if ($Script:BridgeRunning) { "{}" } else { '{"profile_id":"auto","controller":"auto","auto_follow":true}' }
    try { Invoke-RestMethod -Method Post -Uri "$BaseUrl$ep" -Body $body -ContentType "application/json" -TimeoutSec 2 | Out-Null } catch {}
})

$ItemCopyUrl.Add_Click({
    [System.Windows.Forms.Clipboard]::SetText($Script:ShareUrl)
})

$ItemUpdates.Add_Click({
    try {
        $info = Invoke-RestMethod -Method Get -Uri "$BaseUrl/api/app/update-check" -TimeoutSec 8
        if (-not $info.ok) {
            [System.Windows.Forms.MessageBox]::Show($info.error, "Taito Cab Studio Updates") | Out-Null
        } elseif ($info.update_available -and $info.can_self_update) {
            $ans = [System.Windows.Forms.MessageBox]::Show(
                "Taito Controller Adapter v$($info.latest_version) is available (current v$($info.current_version)). Install and restart?",
                "Update Available",
                [System.Windows.Forms.MessageBoxButtons]::YesNo
            )
            if ($ans -eq [System.Windows.Forms.DialogResult]::Yes) {
                Invoke-RestMethod -Method Post -Uri "$BaseUrl/api/app/update-install" -Body "{}" -ContentType "application/json" -TimeoutSec 30 | Out-Null
            }
        } else {
            [System.Windows.Forms.MessageBox]::Show("Taito Cab Studio v$($info.current_version) is up to date.", "Updates") | Out-Null
        }
    } catch {
        [System.Windows.Forms.MessageBox]::Show("Could not check for updates.", "Updates") | Out-Null
    }
})

$ItemLogs.Add_Click({
    if (Test-Path $LogPath) { Start-Process notepad.exe $LogPath } else { Start-Process explorer.exe $LogDir }
})

$Timer = New-Object System.Windows.Forms.Timer
$Timer.Interval = 2000
$Timer.Add_Tick({
    try {
        $resp = Invoke-RestMethod -Method Get -Uri "$BaseUrl/api/state" -TimeoutSec 1
        $st = $resp.state
        $meta = $resp.meta
        $Script:BridgeRunning = [bool]$st.running
        $spd = if ($st.leds) { [int]$st.leds.speedometer } else { 0 }
        $ItemStatus.Text = if ($Script:BridgeRunning) { "● Connected ($($st.controller)) · $spd km/h" } else { "○ Bridge Idle · Ready" }
        $ItemBridge.Text = if ($Script:BridgeRunning) { "Stop Controller Bridge" } else { "Start Controller Bridge" }
        if ($meta.tailscale -and $meta.tailscale.ip) {
            $Script:ShareUrl = "http://$($meta.tailscale.ip):$Port"
            $ItemCopyUrl.Text = "Copy Tailscale URL ($($meta.tailscale.ip))"
        } else {
            $Script:ShareUrl = $BaseUrl
            $ItemCopyUrl.Text = "Copy Local URL (127.0.0.1:$Port)"
        }
    } catch {
        $ItemStatus.Text = "○ Server Offline"
    }
})
$Timer.Start()

$ItemQuit.Add_Click({
    $Timer.Stop()
    try { Invoke-RestMethod -Method Post -Uri "$BaseUrl/api/app/shutdown" -Body "{}" -ContentType "application/json" -TimeoutSec 2 | Out-Null } catch {}
    if ($BackendProc -and -not $BackendProc.HasExited) {
        try { $BackendProc.Kill() } catch {}
    }
    $NotifyIcon.Visible = $false
    $NotifyIcon.Dispose()
    [System.Windows.Forms.Application]::Exit()
})

if ($ServerAlive) { Open-StudioAppWindow }
[System.Windows.Forms.Application]::Run()
$Mutex.ReleaseMutex()
