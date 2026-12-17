# Taito Controller Adapter — macOS Installation & Usage Guide

Control **Densha de GO!** and **Train Simulator** titles on macOS with your **Taito Densha de GO! Shinkansen USB Controller (`0ae4:0005`)** or *Jet de GO!* USB dongle, complete with live LED panel feedback, speed/ATC bar gauges, and **Taito Cab Studio**.

---

## 1. Prerequisites

1. **macOS 13+** with Homebrew installed.
2. Install **Python 3.11+** and **libusb**:
   ```bash
   brew install python libusb
   ```
3. Install **[OpenJoystickDriver](https://github.com/OpenJoystickDriver/OpenJoystickDriver/releases)** into `/Applications`:
   - Open **OpenJoystickDriver.app** once to approve its system permissions / DriverKit extension if prompted.
   - In OpenJoystickDriver: open **Settings → Advanced → Install Command-Line Tool** (`ojd`).
4. Enable the local SDK endpoint and save your control token:
   ```bash
   ojd access enable
   ojd access grant --token densha --scope control
   mkdir -p ~/.config/taito-shinkansen && chmod 700 ~/.config/taito-shinkansen
   printf '%s\n' 'PASTE_TOKEN_HERE' > ~/.config/taito-shinkansen/ojd_token
   chmod 600 ~/.config/taito-shinkansen/ojd_token
   ```
   *(Replace `PASTE_TOKEN_HERE` with the exact token printed by `ojd access grant`.)*

---

## 2. Launching Taito Cab Studio (No Terminal Window Required)

### Option A — Menu Bar & Standalone `.app` (Recommended)
Install **`Taito Cab Studio.app`** into `/Applications` (or `~/Applications`) once:
```bash
chmod +x scripts/install-macos-app.sh
./scripts/install-macos-app.sh
```
- Launch **Taito Cab Studio** from `/Applications`, Spotlight, or Launchpad — **zero Terminal window opens**.
- Lives in the top-right **macOS Menu Bar** (`🚆` tram icon) so you can close the Studio window anytime while playing without interrupting the controller bridge or Tailscale cockpit.
- Includes one-click **Open Studio Window**, **Start/Stop Bridge**, **Copy Tailscale URL**, **Launch in Background at Login**, **Check for Updates**, **View Logs**, and clean **Quit Taito Cab Studio**.

### Option B — Finder `.command` Script
Double-click **`Start Taito Controller Adapter.command`** in this folder if you prefer launching from a Terminal log window.

### Option C — Terminal / Headless Mode
```bash
PYTHONPATH=src python3 -m densha_shinkansen headless -v
# or menu / direct GUI:
PYTHONPATH=src python3 -m densha_shinkansen menu
```

---

## 3. Emulator Setup (RetroArch & PCSX2)

### RetroArch (PS1 / PSP / PS2 / Arcade / Switch / Dreamcast)
Install the bundled autoconfig & input remap files for RetroArch on macOS:
```bash
PYTHONPATH=src python3 -m densha_shinkansen retroarch-config --install
```
For live speed/ATC/door-lamp telemetry from RetroArch, ensure RetroArch's **Network Command Interface** is enabled (`Settings → Network → Network Commands = ON`, UDP port `55355`).

### PCSX2 (PS2 *Shinkansen*, *Train Simulator Kyushu*, *Final*, *Ryojouhen*)
In PCSX2: **Settings → Advanced → Enable PINE** (default IPC socket/slot `28011`). Taito Controller Adapter auto-detects the running game ELF/title and enables live speed, ATC, door lamp, and panel alert lights.

---

## 4. Viewing Taito Cab Studio Over Tailscale (Optional)

1. Install and sign into [Tailscale](https://tailscale.com/download/mac) on this Mac.
2. Taito Cab Studio automatically detects your Tailscale IPv4 (`100.x.y.z`), MagicDNS hostname, and Tailscale peers inside the **Connection** panel.
3. To serve Taito Cab Studio over HTTPS for **iPadOS / iOS "Add to Home Screen"** PWA mode:
   ```bash
   ./scripts/tailscale-serve.sh
   ```
   Then open `https://<your-mac>.ts.net/?view=1` on your remote device.
