import socket

import pytest

import bridge_endpoints as bridges


def test_dual_install_uses_the_same_defaults_as_individual_installs():
    pair = bridges.plan()
    assert pair == {**bridges.plan("zbrush"), **bridges.plan("blender")}
    assert pair["blender"] == {
        "host": "127.0.0.1", "port": 9876,
        "args": ["--host", "127.0.0.1", "--port", "9876"],
    }
    assert pair["zbrush"]["host"] == "127.0.0.1"
    assert pair["zbrush"]["port"] == 9877
    assert pair["zbrush"]["env"] == {
        "ZBRUSH_BRIDGE_HOST": "127.0.0.1", "ZBRUSH_BRIDGE_PORT": "9877"
    }
    assert pair["zbrush"]["plugin_env"] == {
        "DCC_MCP_ZBRUSH_SOCKET_HOST": "127.0.0.1", "DCC_MCP_ZBRUSH_SOCKET_PORT": "9877"
    }


def test_explicit_zbrush_port_keeps_blender_and_updates_both_zbrush_processes():
    pair = bridges.plan(zbrush_port=20001)
    assert pair["blender"] == bridges.plan()["blender"]
    assert pair["zbrush"]["port"] == 20001
    assert pair["zbrush"]["env"]["ZBRUSH_BRIDGE_PORT"] == "20001"
    assert pair["zbrush"]["plugin_env"]["DCC_MCP_ZBRUSH_SOCKET_PORT"] == "20001"


def test_explicit_ports_support_existing_custom_installations():
    pair = bridges.plan(blender_port=9877, zbrush_port=9876)
    assert pair["blender"]["args"] == ["--host", "127.0.0.1", "--port", "9877"]
    assert pair["zbrush"]["port"] == 9876


@pytest.mark.parametrize("kwargs", [
    {"zbrush_port": 9876}, {"blender_port": 9877},
    {"blender_port": 20123, "zbrush_port": 20123},
    {"app": "blender", "zbrush_port": 9877},
    {"app": "zbrush", "blender_port": 9876},
])
def test_reject_conflicts_and_wrong_app(kwargs):
    with pytest.raises(ValueError):
        bridges.plan(**kwargs)


@pytest.mark.parametrize("port", [0, 1023, 65536])
def test_reject_invalid_ports(port):
    for key in ("zbrush_port", "blender_port"):
        with pytest.raises(ValueError):
            bridges.plan(**{key: port})


@pytest.mark.parametrize("owner", ["127.0.0.1", "0.0.0.0"])
def test_preflight_refuses_conflicts_and_releases_partial_binds(owner):
    endpoints = bridges.plan()
    with socket.socket() as occupied:
        occupied.bind((owner, 0))
        occupied.listen(1)
        port = occupied.getsockname()[1]
        with socket.socket() as available:
            available.bind(("127.0.0.1", 0))
            endpoints["zbrush"]["port"] = available.getsockname()[1]
        endpoints["blender"]["port"] = port
        with pytest.raises(RuntimeError, match=f"blender .*:{port}"):
            bridges.check_available(endpoints)
    bridges.check_available(endpoints)
    bridges.check_available(endpoints)


def test_windows_wildcards_are_distinct_from_loopback_listeners_and_connections():
    lines = [
        b"TCP 0.0.0.0:1234 0.0.0.0:0 LISTENING 10",
        b"TCP [::]:9876 [::]:0 LISTENING 21",
        b"TCP 127.0.0.1:1235 0.0.0.0:0 LISTENING 32",
        b"TCP 127.0.0.1:1236 127.0.0.1:25900 ESTABLISHED 43",
        b"UDP 0.0.0.0:1237 *:* 54",
    ]
    assert set(bridges.wildcard_ports(lines)) == {1234, 9876}
