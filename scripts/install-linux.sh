#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"

echo "Installing udev rules for Taito Shinkansen (0ae4:0005) and /dev/uinput..."
sudo cp "$PROJECT_DIR/udev/99-taito-shinkansen.rules" /etc/udev/rules.d/99-taito-shinkansen.rules
echo uinput | sudo tee /etc/modules-load.d/uinput.conf >/dev/null
sudo modprobe uinput
sudo udevadm control --reload-rules
sudo udevadm trigger

if ! id -nG "$USER" | grep -qw input; then
  sudo usermod -aG input "$USER"
  echo "Added $USER to the 'input' group (re-login required if /dev/uinput permission fails)."
fi

APP_DIR="$HOME/.local/share/applications"
ICON_DIR="$HOME/.local/share/icons/hicolor/256x256/apps"
mkdir -p "$APP_DIR" "$ICON_DIR"
python3 "$PROJECT_DIR/scripts/generate_app_icon.py" --png "$ICON_DIR/taito-cab-studio.png"

cat > "$APP_DIR/taito-cab-studio.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Taito Cab Studio
Comment=Taito Controller Adapter dashboard and bridge (no terminal window)
Exec=python3 "$PROJECT_DIR/scripts/taito-cab-tray.py"
Icon=taito-cab-studio
Terminal=false
Categories=Game;Utility;
StartupNotify=true
EOF
chmod +x "$PROJECT_DIR/scripts/taito-cab-tray.py" "$APP_DIR/taito-cab-studio.desktop"

echo "Done! Launch 'Taito Cab Studio' from your desktop app menu (no terminal required), or run:"
echo "  PYTHONPATH=\"$PROJECT_DIR/src\" python3 -m densha_shinkansen gui"
