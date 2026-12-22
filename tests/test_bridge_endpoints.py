import socket

import pytest

import bridge_endpoints as bridges


def test_dual_install_uses_separate_ports_on_localhost():
    pair = bridges.plan()
    assert pair["blender"] == {
        "host": "127.0.0.1", "port": 9877,
        "args": ["--host", "127.0.0.1", "--port", "9877"],
    }
    assert pair["zbrush"] == bridges.plan("zbrush")["zbrush"]
    assert pair["zbrush"]["env"] == {
        "ZBRUSH_BRIDGE_HOST": "127.0.0.1", "ZBRUSH_BRIDGE_PORT": "9876"
    }
    assert bridges.plan("blender")["blender"]["args"] == [
        "--host", "127.0.0.1", "--port", "9876"
    ]


def test_explicit_port_cannot_overlap_zbrush():
    with pytest.raises(ValueError, match="reserved"):
        bridges.plan(blender_port=9876)
    assert bridges.plan("blender", 9876)["blender"]["port"] == 9876
    pair = bridges.plan(blender_port=20001)
    assert pair["blender"]["args"] == ["--host", "127.0.0.1", "--port", "20001"]
    assert pair["zbrush"]["port"] == 9876
    for port in (0, 1023, 65536):
        with pytest.raises(ValueError):
            bridges.plan(blender_port=port)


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
