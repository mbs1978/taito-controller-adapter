# Taito Controller Adapter — iPadOS & iOS Companion Guide

> **Why USB lives on your Mac / PC / Linux / Android host:**
> Apple's iPadOS and iOS sandboxes do not allow Python or third-party user apps to load `libusb` or claim raw vendor USB endpoints (`0ae4:0005`) over USB-C/Lightning.
>
> Instead, **Taito Controller Adapter** pairs your iPad or iPhone seamlessly with a host computer over **Tailscale** or local Wi-Fi in two ways:
> 1. **Taito Cab Studio Cab Display / Remote Dashboard (Installable Safari PWA)**
> 2. **RetroArch iOS/iPadOS Wireless Network Gamepad Input (UDP `55400`)**

---

## 1. Taito Cab Studio on iPad & iPhone (PWA Cab Cockpit)

Turn your iPad or iPhone into a Neo-Zen digital cab speedometer, ATC readout, notch telemetry monitor, fault-lamp panel, and remote profile switcher:

1. **Start Taito Controller Adapter on your USB host** (Mac, Windows, or Linux):
   - Use **GUI** mode or **Headless** mode:
     ```bash
     PYTHONPATH=src python3 -m densha_shinkansen headless -v
     ```
   - *(Optional read-only cab monitor mode so passengers/cab displays can't change profiles:)*
     ```bash
     PYTHONPATH=src python3 -m densha_shinkansen headless --gui-read-only -v
     ```
2. **Expose securely via Tailscale (Recommended for full PWA mode):**
   On your Mac or Linux host:
   ```bash
   ./scripts/tailscale-serve.sh
   ```
   *(Runs `tailscale serve --bg 8765`, providing automatic HTTPS on `https://<your-host>.ts.net`.)*
   - On LAN or plain Tailscale IP, you can also open `http://<HOST_TAILSCALE_OR_LAN_IP>:8765/?view=1`.
3. **Install as a Full-Screen App on iPadOS / iOS:**
   - Open the URL in **Safari** on your iPad or iPhone.
   - Add `?view=1` for the clean, frameless cab cockpit view (or open the **Connection** drawer and tap **Open Cockpit View**).
   - Tap the **Share** button (`[↑]`) → **Add to Home Screen**.
   - Launch **Taito Cab Studio** from your Home Screen!

---

## 2. Playing RetroArch on iPad / iPhone with the Physical Shinkansen Controller

1. Install **RetroArch** from the iOS/iPadOS App Store.
2. In RetroArch on your iPad/iPhone:
   - Go to **Settings → Network → Network Gamepad** → **ON** (port **`55400`**).
3. On your host computer where the Taito Shinkansen controller is plugged in:
   - Either select the **RetroArch UDP** backend inside **Taito Cab Studio**, or run:
     ```bash
     PYTHONPATH=src python3 -m densha_shinkansen bridge \
       --profile retroarch-ps1 \
       --backend retroarch-udp \
       --retroarch-host <IPAD_LAN_OR_TAILSCALE_IP> \
       -v
     ```
   - To keep **Taito Cab Studio** running at the same time:
     ```bash
     PYTHONPATH=src python3 -m densha_shinkansen gui \
       --backend retroarch-udp \
       --retroarch-host <IPAD_LAN_OR_TAILSCALE_IP> \
       -v
     ```
