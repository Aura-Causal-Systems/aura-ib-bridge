"""macOS background service: settings location, launch agent and the restart command."""

from __future__ import annotations

import os
import plistlib
import sys
from pathlib import Path
from xml.sax.saxutils import escape

import pytest

from ib_bridge import cli, config

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(os.name == "nt", reason="POSIX home directory rules")
def test_macos_settings_use_application_support(monkeypatch, tmp_path):
    monkeypatch.delenv("IB_BRIDGE_CONFIG", raising=False)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setenv("HOME", str(tmp_path))
    assert config.config_dir() == tmp_path / "Library" / "Application Support" / "aura-ib-bridge"


def test_launch_agent_template_is_valid_with_awkward_paths():
    data = "/Users/a & b/Library/Application Support/AuraIBBridge"
    template = (ROOT / "packaging" / "macos" / f"{cli.LAUNCHD_LABEL}.plist").read_text(encoding="utf-8")
    agent = plistlib.loads(template.replace("@DATA@", escape(data)).encode("utf-8"))
    assert agent["Label"] == cli.LAUNCHD_LABEL
    assert agent["ProgramArguments"] == [f"{data}/venv/bin/python", "-m", "ib_bridge.cli", "run"]
    assert agent["WorkingDirectory"] == f"{data}/app"
    assert agent["RunAtLoad"] is True and agent["KeepAlive"] == {"SuccessfulExit": False}
    assert agent["EnvironmentVariables"] == {"AURA_BRIDGE_NO_CONSOLE_LOG": "1"}


def test_restart_command_per_platform(monkeypatch):
    monkeypatch.setattr(os, "getuid", lambda: 501, raising=False)
    monkeypatch.setattr(sys, "platform", "darwin")
    assert cli.service_restart_command() == ["launchctl", "kickstart", "-k", f"gui/501/{cli.LAUNCHD_LABEL}"]
    monkeypatch.setattr(sys, "platform", "linux")
    assert cli.service_restart_command() == ["systemctl", "--user", "restart", "aura-ib-bridge.service"]
    monkeypatch.setattr(sys, "platform", "win32")
    assert cli.service_restart_command() is None
    assert cli.main(["restart"]) == 1


def test_installers_reference_the_same_label_and_files():
    mac = (ROOT / "packaging" / "macos" / "install.sh").read_text(encoding="utf-8")
    assert f'LABEL="{cli.LAUNCHD_LABEL}"' in mac
    assert f'LABEL="{cli.LAUNCHD_LABEL}"' in (ROOT / "packaging" / "macos" / "uninstall.sh").read_text(encoding="utf-8")
    for script in (mac, (ROOT / "packaging" / "linux" / "install.sh").read_text(encoding="utf-8")):
        assert "requirements-runtime.txt" in script and "\r" not in script
