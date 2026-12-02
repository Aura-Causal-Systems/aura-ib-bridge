#!/usr/bin/env bash
# Aura IB Bridge - remove the Linux background service. Keeps ~/.config/aura-ib-bridge (token, journal)
# unless --purge is given.
set -euo pipefail
APP="aura-ib-bridge"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}/$APP"
UNIT="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/$APP.service"
systemctl --user disable --now "$APP.service" 2>/dev/null || true
rm -f "$UNIT" "$HOME/.local/bin/$APP"
systemctl --user daemon-reload 2>/dev/null || true
rm -rf "$DATA"
if [ "${1:-}" = "--purge" ]; then rm -rf "${XDG_CONFIG_HOME:-$HOME/.config}/$APP"; echo "Removed settings and token."; fi
echo "Aura IB Bridge removed."