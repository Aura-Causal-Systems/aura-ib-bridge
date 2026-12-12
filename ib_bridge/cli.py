"""Aura IB Bridge - headless command line (Linux background service; works on any OS).

    python -m ib_bridge.cli run      # serve on 127.0.0.1:7801 (what the systemd user service runs)
    python -m ib_bridge.cli pair     # open a desk's setup page with the pairing link
    python -m ib_bridge.cli status   # is the helper up, is TWS connected
    python -m ib_bridge.cli logs     # print the last log lines
    python -m ib_bridge.cli port 7497  # switch TWS port (7496 live, 7497 paper, 4001/4002 Gateway)
    python -m ib_bridge.cli restart  # restart the background service (systemd on Linux, launchd on macOS)

Same guarantees as the tray app: read-only, loopback bind, bearer token. The token is only
ever placed in the pairing URL fragment (never sent to a server) and is not logged.
"""

from __future__ import annotations

import argparse
import json
import os
import logging
import logging.handlers
import shutil
import socket
import subprocess
import sys
import urllib.error
import urllib.request
import webbrowser

from . import __version__
from .branding import APP_NAME
from .config import load_config, log_path, save_config
from .desks import discover_pair_path

log = logging.getLogger("ib_bridge.cli")
LAUNCHD_LABEL = "com.auracausal.ib-bridge"
KNOWN_PORTS = {7496: "TWS live", 7497: "TWS paper", 4001: "IB Gateway live", 4002: "IB Gateway paper"}


def _port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) == 0


def _setup_logging(level: str) -> None:
    path = log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    file_handler = logging.handlers.RotatingFileHandler(path, maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    file_handler.setFormatter(fmt)
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    root.addHandler(file_handler)
    if not os.environ.get("AURA_BRIDGE_NO_CONSOLE_LOG"):  # launchd: the rotating file is the log; stderr keeps crashes only
        console = logging.StreamHandler(sys.stderr)  # systemd captures this in the user journal
        console.setFormatter(fmt)
        root.addHandler(console)
    logging.getLogger("ib_async").setLevel(logging.WARNING)
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)


def cmd_run(_args: argparse.Namespace) -> int:
    import uvicorn

    from .main import create_app

    cfg = load_config(announce=False)
    _setup_logging(cfg.log_level)
    if _port_open(cfg.bind_host, cfg.bind_port):
        log.error("port %s is already in use: %s is probably already running", cfg.bind_port, APP_NAME)
        return 1
    log.info("%s v%s starting (bind %s, TWS %s:%s)", APP_NAME, __version__, cfg.bridge_url, cfg.tws_host, cfg.tws_port)
    app = create_app(cfg=cfg, connect=True)
    uvicorn.run(app, host=cfg.bind_host, port=cfg.bind_port, log_level="warning", loop="asyncio", http="h11",
                ws="none", lifespan="on", access_log=False, log_config=None)
    return 0


def pairing_link(desk_id: str | None = None) -> tuple[str | None, str]:
    """(url, message). url is None when no desk supports pairing."""
    cfg = load_config(announce=False)
    desks = [d for d in cfg.desks if desk_id in (None, d.get("id"))]
    if not desks:
        return None, f"Unknown desk '{desk_id}'. Known: {', '.join(d.get('id', '?') for d in cfg.desks)}"
    for desk in desks:
        pair_path = discover_pair_path(desk["origin"])
        if pair_path:
            return cfg.pairing_url(desk, pair_path), f"Pairing {desk.get('name', desk['origin'])}"
    return None, "No desk is reachable or advertises pairing right now. Check the internet connection and try again."


def _open_in_browser(url: str) -> bool:
    opener = shutil.which("open" if sys.platform == "darwin" else "xdg-open")
    if opener:
        try:
            subprocess.Popen([opener, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            return True
        except OSError:
            pass
    try:
        return webbrowser.open(url)
    except Exception:  # noqa: BLE001 - no browser available; the link is printed instead
        return False


def cmd_pair(args: argparse.Namespace) -> int:
    url, message = pairing_link(args.desk)
    print(message)
    if not url:
        return 1
    if args.print_only or not _open_in_browser(url):
        print("Open this link in the browser you use for the desk (it contains your private helper token):")
        print(url)
    else:
        print("Opened the desk's setup page in your browser. If it did not open, run: aura-ib-bridge pair --print")
    return 0


def cmd_status(_args: argparse.Namespace) -> int:
    cfg = load_config(announce=False)
    print(f"{APP_NAME} v{__version__} | config {cfg.path}")
    port_label = KNOWN_PORTS.get(cfg.tws_port, "custom")
    print(f"TWS {cfg.tws_host}:{cfg.tws_port} ({port_label}): {'listening' if _port_open(cfg.tws_host, cfg.tws_port) else 'not listening'}")
    # The token goes only to this machine's loopback helper, the same request a paired desk makes.
    req = urllib.request.Request(f"http://127.0.0.1:{cfg.bind_port}/health", headers={"Authorization": f"Bearer {cfg.token}"})
    try:
        with urllib.request.urlopen(req, timeout=3) as res:  # noqa: S310 - loopback
            health = json.loads(res.read(65536))
    except urllib.error.HTTPError as e:
        if e.code == 401:
            print(f"Helper: something is running on port {cfg.bind_port} but rejected this settings file's token "
                  "(another copy of the helper, or settings changed). Restart it: aura-ib-bridge restart")
        else:
            print(f"Helper: answered HTTP {e.code} on port {cfg.bind_port}")
        return 1
    except OSError:
        print(f"Helper: not running on port {cfg.bind_port}. Start it with: aura-ib-bridge restart")
        return 1
    print(f"Helper: running (API {health.get('api_version')}) | TWS connected: {health.get('connected')} | "
          f"mode: {health.get('trading_mode') or 'n/a'}")
    return 0


def cmd_logs(args: argparse.Namespace) -> int:
    path = log_path()
    if not path.exists():
        print(f"No log yet at {path}")
        return 1
    print(f"== {path}")
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    print("\n".join(lines[-args.lines:]))
    return 0


def cmd_port(args: argparse.Namespace) -> int:
    cfg = load_config(announce=False)
    cfg.tws_port = args.port
    save_config(cfg)
    print(f"TWS port set to {args.port} ({KNOWN_PORTS.get(args.port, 'custom')}). Apply it with: aura-ib-bridge restart")
    return 0


def service_restart_command() -> list[str] | None:
    """The OS command that (re)starts the installed background service, or None without one."""
    if sys.platform == "darwin":
        return ["launchctl", "kickstart", "-k", f"gui/{os.getuid()}/{LAUNCHD_LABEL}"]
    if sys.platform.startswith("linux"):
        return ["systemctl", "--user", "restart", "aura-ib-bridge.service"]
    return None


def cmd_restart(_args: argparse.Namespace) -> int:
    command = service_restart_command()
    if command is None:
        print("No background service on this system: quit and reopen the helper from its tray icon instead.")
        return 1
    result = subprocess.run(command, check=False)
    print("Helper restarted." if result.returncode == 0 else f"Restart failed ({' '.join(command)} exited {result.returncode}).")
    return result.returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="aura-ib-bridge", description=f"{APP_NAME} v{__version__} (read-only)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("run", help="run the helper in the foreground").set_defaults(func=cmd_run)
    p = sub.add_parser("pair", help="open a desk's setup page with the pairing link")
    p.add_argument("desk", nargs="?", help="desk id (default: first desk that supports pairing)")
    p.add_argument("--print", dest="print_only", action="store_true", help="print the link instead of opening it")
    p.set_defaults(func=cmd_pair)
    sub.add_parser("status", help="show helper and TWS status").set_defaults(func=cmd_status)
    l = sub.add_parser("logs", help="print recent log lines")
    l.add_argument("-n", "--lines", type=int, default=60)
    l.set_defaults(func=cmd_logs)
    t = sub.add_parser("port", help="set the TWS / Gateway API port")
    t.add_argument("port", type=int)
    t.set_defaults(func=cmd_port)
    sub.add_parser("restart", help="restart the background service").set_defaults(func=cmd_restart)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
