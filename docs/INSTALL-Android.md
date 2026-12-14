# Taito Controller Adapter — Android (Termux) Installation & Usage Guide

Use your **Taito Shinkansen USB Controller (`0ae4:0005`)** directly on Android via a USB-C OTG adapter with **no root required**, or bridge from a desktop USB host over LAN/Tailscale to **RetroArch Android**.

---

## Mode A — Direct USB-C OTG on Android (Termux)

### 1. Install Termux & Termux:API
Install **Termux** and **Termux:API** from [F-Droid](https://f-droid.org/) or Termux's official GitHub releases *(do not use the outdated Google Play Store version)*.

### 2. Install Packages in Termux
```bash
pkg update && pkg upgrade -y
pkg install -y python libusb termux-api
```

### 3. Enable RetroArch Network Gamepad
In **RetroArch Android**:
1. Open **Settings → Network → Network Gamepad** → **ON** (UDP port `55400`).
2. *(Optional for live Shinkansen Speed/ATC/Door LEDs on PS1)*: Enable **Settings → Network → Network Commands** → **ON** (UDP port `55355`).

### 4. Plug in Controller & Launch
1. Connect your Taito Shinkansen controller (`0ae4:0005`) to Android via USB-C OTG.
2. Run the launcher from this folder (tap **Allow** on Android's USB permission prompt):
   - **Taito Cab Studio Web GUI (with live gauges + profile switcher):**
     ```bash
     chmod +x scripts/termux-shinkansen.sh
     ./scripts/termux-shinkansen.sh gui 127.0.0.1
     ```
     Then open `http://127.0.0.1:8765` in Chrome/Firefox on Android (or your Tailscale URL from another device).
   - **Headless (no browser auto-open):**
     ```bash
     ./scripts/termux-shinkansen.sh headless 127.0.0.1
     ```
   - **Direct CLI Bridge (e.g., `retroarch-ps1`):**
     ```bash
     ./scripts/termux-shinkansen.sh retroarch-ps1 127.0.0.1
     ```

---

## Mode B — Send Input from Mac / PC / Linux to Android Over LAN or Tailscale

If you prefer plugging the Shinkansen controller into your computer while playing on an Android tablet or handheld:
1. Enable **Settings → Network → Network Gamepad = ON** (port `55400`) in RetroArch Android.
2. On your computer (or inside **Taito Cab Studio** backend settings), run:
   ```bash
   PYTHONPATH=src python3 -m densha_shinkansen bridge \
     --profile retroarch-ps1 \
     --backend retroarch-udp \
     --retroarch-host <ANDROID_LAN_OR_TAILSCALE_IP> \
     -v
   ```
