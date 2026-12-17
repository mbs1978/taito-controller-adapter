<div align="center">

![Taito Controller Adapter — Taito Cab Studio Promotional Banner](docs/assets/promo-banner.png)

# Taito Controller Adapter · Taito Cab Studio

**Turn physical Taito *Densha de GO!* (`TCPP-20011`) and *Jet de GO!* (`TCPP-20005`) hardware into a full interactive cab cockpit across macOS, Windows, Linux, Android, and iPadOS/iOS.**

[![Release](https://img.shields.io/github/v/release/mbs1978/taito-controller-adapter?color=68c5a8&label=Release)](https://github.com/mbs1978/taito-controller-adapter/releases/latest)
[![Platforms](https://img.shields.io/badge/Platforms-macOS%20%7C%20Windows%20%7C%20Linux%20%7C%20Android%20%7C%20iPadOS-e6ac56)](#download-per-platform-packages)
[![Python](https://img.shields.io/badge/Python-3.11%2B-66b3e6)](#quick-start)
[![License](https://img.shields.io/badge/License-MIT-9fb2ae)](LICENSE)

[**Interactive Promotional Page (`docs/index.html`)**](https://mbs1978.github.io/taito-controller-adapter/) · [**Download Latest Release**](https://github.com/mbs1978/taito-controller-adapter/releases/latest) · [**Quick Start**](#quick-start)

</div>

---

## Live Cab & Route Map Demo

*Captured directly from a live **Taito Cab Studio** session — real power/brake notch tracking, 22-LED speedometer, ATC limit targets, Japanese→English spoken translation, station boarding, coastal topography, stop-point countdown, and approaching signal stands.*

![Live Taito Cab Studio Shinkansen Run Demo](docs/assets/demo-live-cab.gif)

---

## Studio Screenshots

| Full Shinkansen Cab & Coastal Map | Live Signal Stand, Stop Point & Speed Alerts | Tailscale / iPad Cockpit View (`/?view=1`) |
|---|---|---|
| ![Taito Cab Studio Shinkansen View](docs/assets/screenshot-studio-shinkansen.png) | ![Yamanote Overspeed & Signal Stand HUD](docs/assets/screenshot-yamanote-alerts.png) | ![Remote Tailscale Cockpit View](docs/assets/screenshot-cockpit-view.png) |
| Full controller replica deck, real 7-segment display, lower fault panel, and San'you coastline map. | 4-lamp Japanese signal stand with distance ahead, overspeed alarm, grade/curve HUD, and passenger load. | Distraction-free secondary display streamed over Tailscale or LAN Wi-Fi (`?view=1`). |

---

## Why Taito Controller Adapter?

- **Real Hardware Feedback:** Drives the Shinkansen controller's physical 7-segment speedometer & ATC display, 22-bar speed meter, 10-LED limit approach bar, door lock lamp (`戸閉`), 8 lower Shinkansen fault lamps (`1U–4U`), and left/right handle rumble motors.
- **No Terminal Window Needed:** Ships with a native **macOS Menu Bar `.app`** (`Taito Cab Studio.app`), **Windows System Tray** applet, and **Linux `.desktop`** launcher with 1-click GitHub updates and clean exit.
- **Interactive English Route Maps:** 35+ routes with coastlines, bays, islands, bridges, mouse-wheel zoom, click-to-jump stations, stop-point countdown, speed-limit alerts, grade/curvature HUD, and signal light stands.
- **Live Japanese → English Translator & Voice:** Captures emulator screens or runs a local RetroArch AI Service (`:4404`) with rail/flight glossaries and selectable text-to-speech voices.
- **Zero-Config Emulator Auto-Detect:** Detects PCSX2 ELF/PINE titles, DuckStation (`DDGoController` & standard pad), RetroArch cores, PPSSPP, Dolphin, RPCS3, Flycast, and PC/Mac simulators.
- **Remote Tailscale Cockpit:** Built-in Tailscale IP / MagicDNS discovery and `--gui-read-only` mode so iPad, phone, or a second computer acts as a real cab instrument cluster.

---

## Download Per-Platform Packages

Pre-built bundles with platform launchers, icons, and setup guides are published on **[GitHub Releases](https://github.com/mbs1978/taito-controller-adapter/releases)** — or can be generated locally with `python3 scripts/build_packages.py`.

| Platform | Package Archive | Included Launcher & Setup | Guide |
|---|---|---|---|
| **macOS** | `taito-controller-adapter-<ver>-macos.tar.gz` | `scripts/install-macos-app.sh` (native Menu Bar `.app`), `Start Taito Controller Adapter.command`, `scripts/tailscale-serve.sh` | [INSTALL-macOS.md](docs/INSTALL-macOS.md) |
| **Windows** | `taito-controller-adapter-<ver>-windows.zip` | `scripts\install-windows.ps1`, `scripts\Taito-Cab-Studio-Tray.ps1`, `scripts\Start-Taito-Controller-Adapter.bat` | [INSTALL-Windows.md](docs/INSTALL-Windows.md) |
| **Linux / SteamOS** | `taito-controller-adapter-<ver>-linux.tar.gz` | `scripts/install-linux.sh` (`.desktop` + `udev`), `scripts/taito-cab-tray.py`, `scripts/run-linux.sh` | [INSTALL-Linux.md](docs/INSTALL-Linux.md) |
| **Android (Termux)** | `taito-controller-adapter-<ver>-android-termux.tar.gz` | `scripts/termux-shinkansen.sh` (USB-C OTG + UDP `55400`) | [INSTALL-Android.md](docs/INSTALL-Android.md) |
| **iPadOS & iOS** | `taito-controller-adapter-<ver>-ios-ipados-pwa.zip` | Safari PWA cockpit (`?view=1`) + RetroArch Network Gamepad guide | [INSTALL-iOS-iPadOS.md](docs/INSTALL-iOS-iPadOS.md) |

---

## Quick Start

### 1. macOS *(Native Menu Bar App — No Terminal Window)*
*(Full guide: [docs/INSTALL-macOS.md](docs/INSTALL-macOS.md))*
1. Install Homebrew dependencies:
   ```bash
   brew install python libusb
   ```
2. Install [OpenJoystickDriver](https://github.com/OpenJoystickDriver/OpenJoystickDriver/releases) into `/Applications`, install the `ojd` CLI (**Settings → Advanced → Install Command-Line Tool**), and save your token:
   ```bash
   ojd access enable
   ojd access grant --token densha --scope control
   mkdir -p ~/.config/taito-shinkansen && chmod 700 ~/.config/taito-shinkansen
   printf '%s\n' 'PASTE_TOKEN_HERE' > ~/.config/taito-shinkansen/ojd_token
   chmod 600 ~/.config/taito-shinkansen/ojd_token
   ```
3. Build and install **`Taito Cab Studio.app`** into `/Applications` (plus RetroArch autoconfigs):
   ```bash
   git clone https://github.com/mbs1978/taito-controller-adapter.git
   cd taito-controller-adapter
   ./scripts/install-macos-app.sh
   PYTHONPATH=src python3 -m densha_shinkansen retroarch-config --install
   ```
   Open **Taito Cab Studio** from `/Applications` or Spotlight — it runs quietly in your **macOS Menu Bar** with 1-click Start/Stop, Open Studio Window, Tailscale URL copy, Launch at Login, and GitHub Updates.

### 2. Windows *(Silent System Tray App)*
*(Full guide: [docs/INSTALL-Windows.md](docs/INSTALL-Windows.md))*
1. Install **Python 3.11+** (check *Add python.exe to PATH*) and [ViGEmBus](https://github.com/nefarius/ViGEmBus/releases).
2. Run [Zadig](https://zadig.akeo.ie/) to bind `TAITO_DENSYA_CON_T02` (`0ae4:0005`) to **WinUSB**, and place `libusb-1.0.dll` in `src\densha_shinkansen\` or `C:\Windows\System32`.
3. Install `vgamepad` + Start Menu & Desktop tray shortcuts (`Taito-Cab-Studio-Tray.ps1`):
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\install-windows.ps1
   ```

### 3. Linux / SteamOS *(Desktop App + `/dev/uinput`)*
*(Full guide: [docs/INSTALL-Linux.md](docs/INSTALL-Linux.md))*
```bash
chmod +x scripts/install-linux.sh scripts/run-linux.sh
./scripts/install-linux.sh
PYTHONPATH=src python3 -m densha_shinkansen retroarch-config --install
```
Launch **Taito Cab Studio** from your desktop app menu (`Terminal=false`), or run `./scripts/run-linux.sh --headless`.

### 4. Android (Termux) & iPadOS / iOS (Tailscale PWA)
- **Android Termux:** Enable RetroArch **Network Gamepad** (`55400`), run `pkg install python libusb termux-api`, then `./scripts/termux-shinkansen.sh gui`. *(See [docs/INSTALL-Android.md](docs/INSTALL-Android.md).)*
- **iPadOS / iOS:** Keep Taito Cab Studio running on your Mac/PC/Linux host, optionally enable HTTPS via `./scripts/tailscale-serve.sh`, open `http://<TAILSCALE_OR_LAN_IP>:8765/?view=1` in Safari, and tap **Share → Add to Home Screen**. *(See [docs/INSTALL-iOS-iPadOS.md](docs/INSTALL-iOS-iPadOS.md).)*

---

## Headless, Tailscale & CLI Modes

```bash
# Headless daemon (no browser; auto-detects emulator/game & keeps remote Tailscale HUD active)
PYTHONPATH=src python3 -m densha_shinkansen headless

# Interactive GUI / specific Tailscale bind / read-only cockpit lock
PYTHONPATH=src python3 -m densha_shinkansen gui --gui-host tailscale --gui-read-only

# Classic terminal menu or profile listing
PYTHONPATH=src python3 -m densha_shinkansen menu
PYTHONPATH=src python3 -m densha_shinkansen profiles
```

---

## Architecture & Supported Systems

| Host OS | Hardware Input | Virtual Gamepad Output |
|---|---|---|
| **macOS** | `libusb-1.0` (`0ae4:0005`) + `IOKit` HID (PS1-USB dongle) | [OpenJoystickDriver (OJD)](https://github.com/OpenJoystickDriver/OpenJoystickDriver) |
| **Linux** | `libusb-1.0` (`0ae4:0005`) + `/dev/input/event*` (PS1-USB dongle) | `/dev/uinput` (pure Python, zero pip deps) |
| **Windows** | `libusb-1.0.dll` (`0ae4:0005` via Zadig WinUSB) + `winmm` (PS1-USB dongle) | `ViGEmBus` via `vgamepad` (Xbox 360 / DualShock 4) |
| **Android** | Termux `termux-usb` (`--usb-fd`) or LAN bridge | RetroArch Network Gamepad (UDP `55400`, no root) |

### Train Simulator Profiles (`TCPP-20011`)
- **`pcsx2-shinkansen`** *(default)* — PS2 PCSX2 **Train Controller → Shinkansen** (`N..P13`, `Release..B7..EB`) + **PINE** LED/ATC/door/rumble telemetry.
- **`pcsx2-type2`** — PS2 PCSX2 **Train Controller → Type 2** (*Densha de Go! 3*, *Train Simulator + Tokyo Kyukou*).
- **`duckstation-native`** / **`retroarch-ps1`** — PS1 DuckStation analog (`DDGoController`) & RetroArch standard pad (*Densha de Go! 1, 2, Nagoya, Pro*, *Kisha de Go!*, *The Train*).
- **`retroarch-psp`**, **`retroarch-n64`**, **`retroarch-dreamcast`**, **`retroarch-saturn`**, **`retroarch-wii`**, **`retroarch-ds`**, **`retroarch-mame`**, **`retroarch-mame-analog`**, **`retroarch-lrps2`**, **`rpcs3-railfan`**, **`switch-yamanote`**, **`pc-trainsim`** (*OpenBVE*, *JR East Train Simulator*, *Train Sim World*).

### Flight Simulator Profiles (`TCPP-20005` via PS1-USB Dongle)
- **`jet-ps1`**, **`jet-ps2`**, **`jet-psp`**, and **`flight-sim`** (*Jet de GO! 1/2/Pocket*, *Pilotwings*, *Ace Combat*, *Sky Odyssey*, *FlightGear*, *X-Plane*, *MSFS*).

---

## Promotional Page Usage

The self-contained promotional microsite lives in [`docs/index.html`](docs/index.html) alongside captured banners, screenshots, and the animated GIF demo in [`docs/assets/`](docs/assets/). You can:
- Serve [`docs/`](docs/) directly via **GitHub Pages** (`Settings → Pages → Deploy from main /docs`) for a hosted landing page at `https://mbs1978.github.io/taito-controller-adapter/`.
- Open `docs/index.html` locally in any browser or reuse `docs/assets/promo-banner.png`, `docs/assets/demo-live-cab.gif`, and `docs/assets/screenshot-*.png` in release notes and social posts.

---

## Development & Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```
