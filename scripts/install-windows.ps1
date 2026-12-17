$ErrorActionPreference = "Stop"

$ProjectDir = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Write-Host "Taito Controller Adapter — Windows Setup" -ForegroundColor Cyan
Write-Host "Project directory: $ProjectDir"

$PythonCmd = $null
if (Get-Command py -ErrorAction SilentlyContinue) {
    $PythonCmd = "py -3"
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    $PythonCmd = "python"
} else {
    Write-Error "Python 3.11+ was not found on PATH. Download it from https://www.python.org/downloads/windows/ and check 'Add python.exe to PATH'."
}

$VerCheck = & cmd /c "$PythonCmd -c `"import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}'); raise SystemExit(0 if sys.version_info >= (3, 11) else 1)`""
if ($LASTEXITCODE -ne 0) {
    Write-Error "Python 3.11+ is required (found $VerCheck)."
}
Write-Host "Detected Python $VerCheck" -ForegroundColor Green

Write-Host "Installing Windows virtual gamepad support (vgamepad / ViGEmBus)..." -ForegroundColor Cyan
Push-Location $ProjectDir
try {
    & cmd /c "$PythonCmd -m pip install `".[windows]`""
} finally {
    Pop-Location
}

$LocalDll = Join-Path $ProjectDir "src\densha_shinkansen\libusb-1.0.dll"
$SysDll = "C:\Windows\System32\libusb-1.0.dll"
if (-not (Test-Path $LocalDll) -and -not (Test-Path $SysDll)) {
    Write-Warning "libusb-1.0.dll was not found in src\densha_shinkansen\ or C:\Windows\System32\."
    Write-Host "For Shinkansen USB controller support (0ae4:0005):" -ForegroundColor Yellow
    Write-Host "  1. Run Zadig (https://zadig.akeo.ie/) and bind TAITO_DENSYA_CON_T02 (0ae4:0005) to WinUSB."
    Write-Host "  2. Copy MS64\dll\libusb-1.0.dll from https://libusb.info/ into: $LocalDll"
} else {
    Write-Host "libusb-1.0.dll found." -ForegroundColor Green
}

Write-Host ""
Write-Host "Installing Start Menu & Desktop shortcuts for Taito Cab Studio (no console window)..." -ForegroundColor Cyan
$TrayIcoDir = Join-Path $env:LOCALAPPDATA "TaitoControllerAdapter\Logs"
New-Item -ItemType Directory -Force -Path $TrayIcoDir | Out-Null
$TrayIco = Join-Path $TrayIcoDir "studio.ico"
& cmd /c "$PythonCmd `"$ProjectDir\scripts\generate_app_icon.py`" --ico `"$TrayIco`""

$TrayScript = Join-Path $ProjectDir "scripts\Taito-Cab-Studio-Tray.ps1"
$WshShell = New-Object -ComObject WScript.Shell
foreach ($ShortcutDir in @(
    [Environment]::GetFolderPath("Programs"),
    [Environment]::GetFolderPath("Desktop")
)) {
    if ($ShortcutDir -and (Test-Path $ShortcutDir)) {
        $LnkPath = Join-Path $ShortcutDir "Taito Cab Studio.lnk"
        $Lnk = $WshShell.CreateShortcut($LnkPath)
        $Lnk.TargetPath = "powershell.exe"
        $Lnk.Arguments = "-WindowStyle Hidden -NoProfile -ExecutionPolicy Bypass -File `"$TrayScript`""
        $Lnk.WorkingDirectory = $ProjectDir
        if (Test-Path $TrayIco) { $Lnk.IconLocation = $TrayIco }
        $Lnk.Description = "Taito Cab Studio system tray & controller adapter"
        $Lnk.Save()
    }
}

Write-Host ""
Write-Host "Setup complete! Launch 'Taito Cab Studio' from your Start Menu or Desktop shortcut (no console window)," -ForegroundColor Green
Write-Host "or run from terminal: $ProjectDir\scripts\Start-Taito-Controller-Adapter.bat"
