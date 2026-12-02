#!/usr/bin/env bash
# Aura IB Bridge - Linux installer (per user, no root). Tested target: Ubuntu 24.04.
# Installs a private Python environment, a systemd user service that starts at login,
# and the `aura-ib-bridge` command. Read-only bridge: it never sends orders.
set -euo pipefail

APP="aura-ib-bridge"
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}/$APP"
BIN="$HOME/.local/bin"
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
PY="${PYTHON:-python3}"

say() { printf '\n== %s\n' "$*"; }
fail() { printf '\nERROR: %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" -ne 0 ] || fail "Run this as your normal user, not with sudo."
command -v "$PY" >/dev/null || fail "python3 not found. Install it: sudo apt install python3"
"$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)' || fail "Python 3.12 or newer is required (Ubuntu 24.04 ships 3.12)."
"$PY" -c 'import venv, ensurepip' 2>/dev/null || fail "Python venv support is missing. Install it: sudo apt install python3-venv"
command -v systemctl >/dev/null || fail "systemd is required for the background service."
[ -f "$SRC/ib_bridge/__init__.py" ] && [ -f "$SRC/instruments.json" ] || fail "Run install.sh from the extracted release folder."

VERSION="$("$PY" -c "import re,sys; print(re.search(r'__version__ = \"([^\"]+)\"', open(sys.argv[1]).read()).group(1))" "$SRC/ib_bridge/__init__.py")"
say "Installing Aura IB Bridge $VERSION into $DATA"
systemctl --user stop "$APP.service" 2>/dev/null || true
mkdir -p "$DATA" "$BIN" "$UNIT_DIR"
rm -rf "$DATA/app.new"
mkdir -p "$DATA/app.new"
cp -r "$SRC/ib_bridge" "$SRC/instruments.json" "$SRC/requirements-runtime.txt" "$DATA/app.new/"
[ -d "$DATA/venv" ] || "$PY" -m venv "$DATA/venv"
"$DATA/venv/bin/python" -m pip install --quiet --upgrade pip
"$DATA/venv/bin/python" -m pip install --quiet -r "$DATA/app.new/requirements-runtime.txt"
rm -rf "$DATA/app"
mv "$DATA/app.new" "$DATA/app"

cat > "$BIN/$APP" <<EOF
#!/usr/bin/env bash
cd "$DATA/app" && exec "$DATA/venv/bin/python" -m ib_bridge.cli "\$@"
EOF
chmod 755 "$BIN/$APP"
cp "$SRC/packaging/linux/uninstall.sh" "$DATA/uninstall.sh" && chmod 755 "$DATA/uninstall.sh"

sed -e "s#@DATA@#$DATA#g" "$SRC/packaging/linux/aura-ib-bridge.service" > "$UNIT_DIR/$APP.service"
systemctl --user daemon-reload
systemctl --user enable --now "$APP.service"

say "Waiting for the helper to start"
for _ in $(seq 1 20); do
  "$BIN/$APP" status >/dev/null 2>&1 && break
  sleep 0.5
done
"$BIN/$APP" status || true

case ":$PATH:" in *":$BIN:"*) ;; *) echo "Note: $BIN is not on your PATH yet; log out and back in, or run $BIN/$APP";; esac

say "Pairing with the desk"
"$BIN/$APP" pair || echo "Pair later with: $APP pair"
cat <<EOF

Done. The helper now starts automatically when you log in.
  $APP status     helper and TWS status
  $APP pair       open the desk setup page with your pairing link
  $APP port 7497  use TWS paper (7496 live, 4001/4002 IB Gateway), then: systemctl --user restart $APP
  $APP logs       recent log lines
Uninstall: $DATA/uninstall.sh  (add --purge to also remove the token and settings)
EOF
