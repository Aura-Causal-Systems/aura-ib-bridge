#!/bin/bash
# Aura IB Bridge - macOS installer (per user, no admin rights). Apple silicon and Intel.
# Installs a private Python environment, a launch agent that starts the helper at login,
# and the `aura-ib-bridge` command. Read-only bridge: it never sends orders.
set -euo pipefail

APP="aura-ib-bridge"
LABEL="com.auracausal.ib-bridge"
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DATA="$HOME/Library/Application Support/AuraIBBridge"
BIN="$HOME/.local/bin"
AGENT="$HOME/Library/LaunchAgents/$LABEL.plist"
DOMAIN="gui/$(id -u)"

say() { printf '\n== %s\n' "$*"; }
fail() { printf '\nERROR: %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" -ne 0 ] || fail "Run this as your normal user, not with sudo."
[ "$(uname -s)" = "Darwin" ] || fail "This installer is for macOS. Use the Linux package on Linux."
[ -f "$SRC/ib_bridge/__init__.py" ] && [ -f "$SRC/instruments.json" ] || fail "Run install.sh from the extracted release folder."

# Python 3.12+: PYTHON override, then PATH, Homebrew and python.org locations.
PY=""
for c in "${PYTHON:-}" python3.13 python3.12 python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 \
         /Library/Frameworks/Python.framework/Versions/3.13/bin/python3 /Library/Frameworks/Python.framework/Versions/3.12/bin/python3; do
  [ -n "$c" ] || continue
  command -v "$c" >/dev/null 2>&1 || continue
  if "$c" -c 'import sys, venv; sys.exit(0 if sys.version_info >= (3, 12) else 1)' >/dev/null 2>&1; then PY="$(command -v "$c")"; break; fi
done
[ -n "$PY" ] || fail "Python 3.12 or newer is required. Install it from https://www.python.org/downloads/macos/ (or: brew install python@3.12), then run ./install.sh again."

VERSION="$("$PY" -c "import re,sys; print(re.search(r'__version__ = \"([^\"]+)\"', open(sys.argv[1]).read()).group(1))" "$SRC/ib_bridge/__init__.py")"
say "Installing Aura IB Bridge $VERSION with $PY"
launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
mkdir -p "$DATA" "$BIN" "$HOME/Library/LaunchAgents"
rm -rf "$DATA/app.new"
mkdir -p "$DATA/app.new"
cp -R "$SRC/ib_bridge" "$SRC/instruments.json" "$SRC/requirements-runtime.txt" "$DATA/app.new/"
[ -x "$DATA/venv/bin/python" ] || "$PY" -m venv "$DATA/venv"
"$DATA/venv/bin/python" -m pip install --quiet --upgrade pip
# certifi: python.org's macOS Python has no CA certificates for the desk pairing check.
"$DATA/venv/bin/python" -m pip install --quiet -r "$DATA/app.new/requirements-runtime.txt" "certifi>=2024.2.2"
rm -rf "$DATA/app"
mv "$DATA/app.new" "$DATA/app"
cp "$SRC/packaging/macos/uninstall.sh" "$DATA/uninstall.sh" && chmod 755 "$DATA/uninstall.sh"

cat > "$BIN/$APP" <<EOF
#!/bin/bash
cd "$DATA/app" && exec "$DATA/venv/bin/python" -m ib_bridge.cli "\$@"
EOF
chmod 755 "$BIN/$APP"

"$PY" - "$SRC/packaging/macos/$LABEL.plist" "$AGENT" "$DATA" <<'PYEOF'
import sys
from xml.sax.saxutils import escape
template, target, data = sys.argv[1:4]
with open(template, encoding="utf-8") as f:
    text = f.read().replace("@DATA@", escape(data))
with open(target, "w", encoding="utf-8") as f:
    f.write(text)
PYEOF
plutil -lint "$AGENT" >/dev/null || fail "Launch agent file is invalid: $AGENT"
launchctl bootstrap "$DOMAIN" "$AGENT"

say "Waiting for the helper to start"
for _ in $(seq 1 30); do
  "$BIN/$APP" status >/dev/null 2>&1 && break
  sleep 0.5
done
"$BIN/$APP" status || true

say "Pairing with the desk"
"$BIN/$APP" pair || echo "Pair later with: $BIN/$APP pair"

cat <<EOF

Done. The helper now starts automatically when you log in.
  $APP status     helper and TWS status
  $APP pair       open the desk setup page with your pairing link
  $APP port 7497  use TWS paper (7496 live, 4001/4002 IB Gateway), then: $APP restart
  $APP logs       recent log lines
Uninstall: "$DATA/uninstall.sh"  (add --purge to also remove the token and settings)
EOF
case ":$PATH:" in
  *":$BIN:"*) ;;
  *) printf '\nThe %s command is in %s, which is not on your PATH yet. To add it, run:\n  echo '"'"'export PATH="$HOME/.local/bin:$PATH"'"'"' >> ~/.zprofile\nthen open a new Terminal window. Until then use: %s/%s\n' "$APP" "$BIN" "$BIN" "$APP";;
esac