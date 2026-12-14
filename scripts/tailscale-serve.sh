#!/usr/bin/env bash
set -euo pipefail

PORT="${1:-8765}"

if ! command -v tailscale >/dev/null 2>&1; then
  echo "Error: 'tailscale' CLI not found. Install Tailscale first: https://tailscale.com/download" >&2
  exit 1
fi

echo "Exposing Taito Cab Studio (http://127.0.0.1:${PORT}) over HTTPS via Tailscale Serve..."
tailscale serve --bg "$PORT"

DNS_NAME="$(tailscale status --json | python3 -c 'import json,sys; d=json.load(sys.stdin); print((d.get("Self") or {}).get("DNSName","").rstrip("."))' 2>/dev/null || true)"
if [ -n "$DNS_NAME" ]; then
  echo ""
  echo "Ready! Open on any Tailscale device (including iPadOS / iOS Safari -> Add to Home Screen):"
  echo "  Dashboard:    https://${DNS_NAME}"
  echo "  Cockpit View: https://${DNS_NAME}/?view=1"
fi
