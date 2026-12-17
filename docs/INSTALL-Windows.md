# Taito Controller Adapter — Windows Installation & Usage Guide

Run **Taito Controller Adapter** and **Taito Cab Studio** on Windows 10 / 11 with virtual Xbox 360 / DualShock 4 emulation via **ViGEmBus** (`vgamepad`) and direct USB LED control via **WinUSB + libusb**.

---

## 1. Prerequisites

1. **Python 3.11 or newer**:
   - Download from [python.org/downloads](https://www.python.org/downloads/windows/).
   - **Important:** Check **"Add python.exe to PATH"** during installation.
2. **Virtual Gamepad Support (`vgamepad` + ViGEmBus)**:
   Run the included PowerShell setup script (or `pip install` manually):
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\install-windows.ps1
   ```
   Or manually in PowerShell / Command Prompt:
   ```powershell
   pip install ".[windows]"
   ```
   *(If ViGEmBus isn't installed yet, install the [ViGEmBus driver](https://github.com/nefarius/ViGEmBus/releases) and reboot if prompted.)*
3. **WinUSB Driver & `libusb-1.0.dll` (for Shinkansen USB LEDs & Direct Handle Reading)**:
   - Plug in your **Taito Shinkansen Controller (`0ae4:0005`)**.
   - Download and run **[Zadig](https://zadig.akeo.ie/)**:
     1. Open **Options → List All Devices**.
     2. Select **`TAITO_DENSYA_CON_T02`** (USB ID `0AE4` / `0005`).
     3. Set the target driver to **WinUSB** and click **Replace Driver** / **Install Driver**.
   - Download **[libusb Windows binaries](https://libusb.info/)** (`MS64\dll\libusb-1.0.dll` for 64-bit Python) and copy `libusb-1.0.dll` into either:
     - `src\densha_shinkansen\libusb-1.0.dll`, **or**
     - `C:\Windows\System32\libusb-1.0.dll`.

---

## 2. Launching Taito Cab Studio

### Option A — System Tray App & Start Menu Shortcut (No Console Window, Recommended)
Running `.\scripts\install-windows.ps1` creates Start Menu and Desktop shortcuts named **Taito Cab Studio** pointing to `scripts\Taito-Cab-Studio-Tray.ps1`.
- Opens a Windows system tray icon (`Open Studio Window`, `Start/Stop Bridge`, `Copy Tailscale URL`, `Check for Updates`, `View Logs`, `Quit`) with **no black console window**.
- Closing the Studio window leaves the controller bridge running in the tray until you click **Quit**.

### Option B — Batch Launcher / Headless CLI
Double-click **`scripts\Start-Taito-Controller-Adapter.bat`** (or pass `--headless` for background mode).

---

## 3. Emulator Configuration

- **PCSX2:** Enable **Settings → Advanced → Enable PINE** (port `28011`) for live Speed, ATC, Door Lock, and Shinkansen fault-panel LED telemetry.
- **RetroArch:** Enable **Settings → Network → Network Commands = ON** (UDP port `55355`) and install autoconfigs:
  ```powershell
  $env:PYTHONPATH = "$PWD\src"
  python -m densha_shinkansen retroarch-config --install
  ```

---

## 4. Remote Access via Tailscale (Optional)

With [Tailscale for Windows](https://tailscale.com/download/windows) active, open **Taito Cab Studio**'s **Connection** drawer to view your Windows Tailscale IP (`100.x.y.z`), MagicDNS URL, and copy the `?view=1` cockpit link for iPad, Mac, or phone.
