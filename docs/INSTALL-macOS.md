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

## 2. Launching Taito Cab Studio (GUI)

### Option A — Finder Double-Click (Recommended)
Double-click **`Start Taito Controller Adapter.command`** in this folder.
- Automatically launches OpenJoystickDriver if it isn't running.
- Starts the controller bridge and opens **Taito Cab Studio** in your browser at `http://127.0.0.1:8765`.

### Option B — Terminal
```bash
PYTHONPATH=src python3 -m densha_shinkansen gui -v
```

### Option C — Headless / Background Mode (No Browser Window)
Use this when driving from another device (iPad, Windows PC, Steam Deck) or running in the background:
```bash
./"Start Taito Controller Adapter.command" --headless
# or:
PYTHONPATH=src python3 -m densha_shinkansen headless -v
```

### Option D — Interactive Terminal Menu (CLI Only)
```bash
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
