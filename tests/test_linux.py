"""Linux background service: settings location, token file permissions and the command line."""

from __future__ import annotations

import inspect
import os
import stat
import sys

import pytest

from ib_bridge import cli, config


@pytest.mark.skipif(os.name == "nt" or sys.platform == "darwin", reason="POSIX path and permission rules")
def test_linux_settings_use_xdg_config_and_owner_only_file(tmp_path, monkeypatch):
    monkeypatch.delenv("IB_BRIDGE_CONFIG", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    cfg = config.load_config(announce=False)
    path = tmp_path / "xdg" / "aura-ib-bridge" / "bridge.json"
    assert cfg.path == str(path) and path.exists()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert len(cfg.token) > 30


@pytest.mark.skipif(os.name == "nt" or sys.platform == "darwin", reason="POSIX path rules")
def test_linux_default_is_dot_config(monkeypatch, tmp_path):
    monkeypatch.delenv("IB_BRIDGE_CONFIG", raising=False)
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert config.config_dir() == tmp_path / ".config" / "aura-ib-bridge"


def test_pairing_link_only_for_desks_that_advertise_pairing(tmp_path, monkeypatch):
    monkeypatch.setenv("IB_BRIDGE_CONFIG", str(tmp_path / "bridge.json"))
    monkeypatch.setattr(cli, "discover_pair_path", lambda origin: "/setup" if "causalcopilot" in origin else None)
    url, _ = cli.pairing_link()
    cfg = config.load_config(announce=False)
    assert url == f"https://causalcopilot.netlify.app/setup#pair={cfg.token}&bridge=http://localhost:7801"
    assert cli.pairing_link("bond-copilot")[0] is None
    assert cli.pairing_link("nope")[0] is None


def test_port_command_persists(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("IB_BRIDGE_CONFIG", str(tmp_path / "bridge.json"))
    assert cli.main(["port", "7497"]) == 0
    assert config.load_config(announce=False).tws_port == 7497
    assert "TWS paper" in capsys.readouterr().out


def test_cli_is_read_only_and_never_logs_the_token():
    src = inspect.getsource(cli)
    for name in ("placeOrder", "cancelOrder", "reqGlobalCancel", "whatIfOrder", "exerciseOptions", "modifyOrder"):
        assert name not in src
    assert "log.info(url" not in src and "log.info(cfg.token" not in src
