#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"

if ! command -v python3 >/dev/null 2>&1; then
  echo "Error: python3 (3.11+) is required." >&2
  exit 1
fi

if ! python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)'; then
  echo "Error: Python 3.11+ is required (found $(python3 --version))." >&2
  exit 1
fi

if [ ! -w /dev/uinput ] 2>/dev/null; then
  echo "Warning: /dev/uinput is not writable by $USER."
  echo "If virtual gamepad creation fails, run: $PROJECT_DIR/scripts/install-linux.sh"
fi

if [ "${1:-}" = "--headless" ] || [ "${TAITO_HEADLESS:-0}" = "1" ]; then
  exec env PYTHONPATH="$PROJECT_DIR/src" python3 -m densha_shinkansen headless -v
fi

exec env PYTHONPATH="$PROJECT_DIR/src" python3 -m densha_shinkansen gui -v
