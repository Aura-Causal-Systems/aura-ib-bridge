#!/bin/bash
# Aura IB Bridge - remove the macOS background service. Keeps
# ~/Library/Application Support/aura-ib-bridge (token, journal) unless --purge is given.
set -euo pipefail
LABEL="com.auracausal.ib-bridge"
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
rm -f "$HOME/Library/LaunchAgents/$LABEL.plist" "$HOME/.local/bin/aura-ib-bridge"
rm -rf "$HOME/Library/Application Support/AuraIBBridge"
if [ "${1:-}" = "--purge" ]; then rm -rf "$HOME/Library/Application Support/aura-ib-bridge"; echo "Removed settings and token."; fi
echo "Aura IB Bridge removed."