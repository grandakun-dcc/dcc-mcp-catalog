from __future__ import annotations

from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib


import bridge_endpoints

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "docs" / "codex-config.example.toml"


def test_codex_config_example_is_safe_and_parseable():
    raw = EXAMPLE.read_text(encoding="utf-8")
    config = tomllib.loads(raw)
    servers = config["mcp_servers"]

    assert set(servers) == {
        "dcc_maya",
        "zbrush",
        "painter",
        "toolbag",
        "blender",
        "photoshop",
    }
    assert all(server["enabled"] is False for server in servers.values())
    assert all("<" in server["command"] for server in servers.values())
    endpoints = bridge_endpoints.plan()
    assert servers["zbrush"]["args"] == ["serve"]
    assert servers["zbrush"]["env"] == endpoints["zbrush"]["env"]
    assert servers["blender"]["args"] == endpoints["blender"]["args"]
    assert servers["dcc_maya"]["args"] == ["-m", "maya_mcp.server"]
    assert servers["dcc_maya"]["env"]["PYTHONUTF8"] == "1"
    assert servers["painter"]["args"] == ["-m", "substancepainter_mcp", "serve"]
    assert servers["photoshop"]["env"]["PS_MCP_FACADE"] == "1"
    assert "token" not in raw.lower()
    assert "api_key" not in raw.lower()
