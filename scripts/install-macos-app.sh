#!/usr/bin/env bash
set -euo pipefail

SCRIPT_PATH="${BASH_SOURCE[0]}"
PROJECT_DIR="$(cd "$(dirname "$SCRIPT_PATH")/.." && pwd -P)"
PORT="${TAITO_GUI_PORT:-8765}"

# Prefer /Applications if writable, otherwise ~/Applications
DEST_DIR="${1:-}"
if [ -z "$DEST_DIR" ]; then
  if [ -w "/Applications" ]; then
    DEST_DIR="/Applications"
  else
    DEST_DIR="$HOME/Applications"
  fi
fi

mkdir -p "$DEST_DIR"
APP_BUNDLE="$DEST_DIR/Taito Cab Studio.app"
CONTENTS="$APP_BUNDLE/Contents"
MACOS_DIR="$CONTENTS/MacOS"
RES_DIR="$CONTENTS/Resources"

# Locate Python 3.11+
PYTHON_BIN=""
for candidate in /opt/homebrew/bin/python3 /usr/local/bin/python3 "$(command -v python3 || true)"; do
  if [ -n "$candidate" ] && [ -x "$candidate" ]; then
    if "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1; then
      PYTHON_BIN="$("$candidate" -c 'import sys; print(sys.executable)')"
      break
    fi
  fi
done
if [ -z "$PYTHON_BIN" ]; then
  echo "Error: Python 3.11+ is required (install via: brew install python)." >&2
  exit 1
fi

APP_VERSION="$("$PYTHON_BIN" -c 'import tomllib; from pathlib import Path; print(tomllib.loads(Path("'"$PROJECT_DIR"'/pyproject.toml").read_text())["project"]["version"])')"

rm -rf "$APP_BUNDLE"
mkdir -p "$MACOS_DIR" "$RES_DIR"

# Generate macOS AppIcon.icns
"$PYTHON_BIN" "$PROJECT_DIR/scripts/generate_app_icon.py" --icns "$RES_DIR/AppIcon.icns"

# Write Info.plist (LSUIElement=true runs quietly in Menu Bar with zero Terminal window)
cat > "$CONTENTS/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key>
  <string>Taito Cab Studio</string>
  <key>CFBundleDisplayName</key>
  <string>Taito Cab Studio</string>
  <key>CFBundleIdentifier</key>
  <string>com.taito.controlleradapter</string>
  <key>CFBundleVersion</key>
  <string>$APP_VERSION</string>
  <key>CFBundleShortVersionString</key>
  <string>$APP_VERSION</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>CFBundleExecutable</key>
  <string>TaitoCabStudio</string>
  <key>CFBundleIconFile</key>
  <string>AppIcon</string>
  <key>LSMinimumSystemVersion</key>
  <string>12.0</string>
  <key>LSUIElement</key>
  <true/>
  <key>NSHighResolutionCapable</key>
  <true/>
  <key>TaitoProjectDir</key>
  <string>$PROJECT_DIR</string>
  <key>TaitoPythonBin</key>
  <string>$PYTHON_BIN</string>
  <key>TaitoGuiPort</key>
  <integer>$PORT</integer>
</dict>
</plist>
EOF

# Compile native Swift Menu Bar app when swiftc is available; otherwise fall back to silent shell launcher
if command -v swiftc >/dev/null 2>&1; then
  swiftc -O -parse-as-library \
    -framework Cocoa -framework Foundation \
    "$PROJECT_DIR/scripts/TaitoCabMenu.swift" \
    -o "$MACOS_DIR/TaitoCabStudio"
  if command -v codesign >/dev/null 2>&1; then
    codesign --force --sign - "$APP_BUNDLE" >/dev/null 2>&1 || true
  fi
  echo "Built native Menu Bar app: $APP_BUNDLE (v$APP_VERSION)"
else
  cat > "$MACOS_DIR/TaitoCabStudio" <<'LAUNCHER'
#!/usr/bin/env bash
set -euo pipefail
CONTENTS_DIR="$(cd "$(dirname "$0")/.." && pwd -P)"
PROJECT_DIR="$(/usr/libexec/PlistBuddy -c 'Print :TaitoProjectDir' "$CONTENTS_DIR/Info.plist")"
PYTHON_BIN="$(/usr/libexec/PlistBuddy -c 'Print :TaitoPythonBin' "$CONTENTS_DIR/Info.plist")"
PORT="$(/usr/libexec/PlistBuddy -c 'Print :TaitoGuiPort' "$CONTENTS_DIR/Info.plist")"
LOG_DIR="$HOME/Library/Logs/TaitoControllerAdapter"
mkdir -p "$LOG_DIR"
if ! curl -fsS "http://127.0.0.1:$PORT/api/app/info" >/dev/null 2>&1; then
  PYTHONPATH="$PROJECT_DIR/src" PYTHONUNBUFFERED=1 \
    nohup "$PYTHON_BIN" -m densha_shinkansen headless --gui-port "$PORT" >"$LOG_DIR/studio.log" 2>&1 &
  for _ in $(seq 1 25); do
    curl -fsS "http://127.0.0.1:$PORT/api/app/info" >/dev/null 2>&1 && break
    sleep 0.2
  done
fi
PYTHONPATH="$PROJECT_DIR/src" "$PYTHON_BIN" -c "from densha_shinkansen.app_lifecycle import open_studio_window; open_studio_window('http://127.0.0.1:$PORT/')"
LAUNCHER
  chmod +x "$MACOS_DIR/TaitoCabStudio"
  echo "Built silent launcher app (swiftc not found fallback): $APP_BUNDLE (v$APP_VERSION)"
fi
