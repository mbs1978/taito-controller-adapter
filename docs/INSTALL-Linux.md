# Taito Controller Adapter — Linux & SteamOS Installation Guide

Run **Taito Controller Adapter** and **Taito Cab Studio** natively on Linux (Ubuntu, Debian, Fedora, Arch, SteamOS) using `/dev/uinput` virtual gamepads and userspace `libusb`.

---

## 1. Install System Packages

Ensure **Python 3.11+** and **`libusb-1.0`** are installed:

- **Debian / Ubuntu / Mint:**
  ```bash
  sudo apt update && sudo apt install -y python3 libusb-1.0-0
  ```
- **Fedora:**
  ```bash
  sudo dnf install -y python3 libusb1
  ```
- **Arch / Manjaro / SteamOS:**
  ```bash
  sudo pacman -S --needed python libusb
  ```

*(Verify `python3 --version` reports 3.11 or higher.)*

---

## 2. Install USB & `/dev/uinput` Permissions

Run the setup script from the root of this extracted package:
```bash
chmod +x scripts/install-linux.sh scripts/run-linux.sh scripts/tailscale-serve.sh
./scripts/install-linux.sh
```
This script:
1. Installs `udev/99-taito-shinkansen.rules` into `/etc/udev/rules.d/` so `0ae4:0005` requires no `sudo`.
2. Loads the `uinput` kernel module and persists it in `/etc/modules-load.d/uinput.conf`.
3. Adds your user to the `input` group. *(If `/dev/uinput` permission is denied right after setup, log out and back in or run `newgrp input`.)*

---

## 3. Launching Taito Cab Studio

### GUI Mode (Browser Dashboard)
```bash
./scripts/run-linux.sh
```
*(Equivalent to `PYTHONPATH=src python3 -m densha_shinkansen gui -v`.)*

### Headless Mode (Background / Server / Steam Deck Gaming Mode)
```bash
./scripts/run-linux.sh --headless
```
*(Equivalent to `PYTHONPATH=src python3 -m densha_shinkansen headless -v`.)*

### Terminal Menu Mode
```bash
PYTHONPATH=src python3 -m densha_shinkansen menu
```

---

## 4. Emulator Setup & Tailscale

- **PCSX2:** Enable **Settings → Advanced → Enable PINE** (`28011`) for live Speed, ATC, Door Lamp, and lower-panel indicator sync.
- **RetroArch:** Install autoconfigs & remaps:
  ```bash
  PYTHONPATH=src python3 -m densha_shinkansen retroarch-config --install
  ```
  Enable **Network Commands = ON** (port `55355`) for PS1 live speed/door telemetry.
- **Tailscale HTTPS PWA Serve (for iPadOS/iOS cockpit display):**
  ```bash
  ./scripts/tailscale-serve.sh
  ```
