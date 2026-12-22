import socket
from contextlib import ExitStack
from types import SimpleNamespace

import pytest

import bridge_endpoints as bridges
import configure_blender


def test_plan_matches_both_sides():
    pair = bridges.plan()
    assert pair["blender"] == {
        "host": "127.0.0.2", "port": 9876,
        "args": ["--host", "127.0.0.2", "--port", "9876"],
    }
    assert pair["zbrush"] == bridges.plan("zbrush")["zbrush"]
    assert pair["zbrush"]["env"] == {
        "ZBRUSH_BRIDGE_HOST": "127.0.0.1", "ZBRUSH_BRIDGE_PORT": "9876"
    }
    assert bridges.plan("blender")["blender"]["args"] == [
        "--host", "127.0.0.1", "--port", "9876"
    ]
    assert bridges.plan(blender_port=20001)["blender"]["args"] == [
        "--host", "127.0.0.1", "--port", "20001"
    ]
    for port in (0, 1023, 65536):
        with pytest.raises(ValueError):
            bridges.plan(blender_port=port)


@pytest.mark.parametrize("reverse", [True, False])
def test_same_port_routes_to_correct_listener_in_either_order(reverse):
    endpoints = bridges.plan()
    names = list(endpoints)
    if reverse:
        names.reverse()
    port = 0
    with ExitStack() as stack:
        listeners = {}
        for name in names:
            sock = stack.enter_context(socket.socket())
            sock.settimeout(2)
            sock.bind((endpoints[name]["host"], port))
            port = endpoints[name]["port"] = sock.getsockname()[1]
            sock.listen()
            listeners[name] = sock
        for name, sock in listeners.items():
            with socket.create_connection((endpoints[name]["host"], port), timeout=2) as client:
                with sock.accept()[0] as peer:
                    peer.sendall(name.encode())
                assert client.recv(16) == name.encode()
        with pytest.raises(RuntimeError, match="zbrush"):
            bridges.check_available(endpoints)


@pytest.mark.parametrize("owner", ["127.0.0.2", "0.0.0.0"])
def test_preflight_refuses_conflicts_and_releases_partial_binds(owner):
    endpoints = bridges.plan()
    with socket.socket() as occupied:
        occupied.bind((owner, 0))
        occupied.listen(1)
        port = occupied.getsockname()[1]
        for item in endpoints.values():
            item["port"] = port
        with pytest.raises(RuntimeError, match=f":{port}"):
            bridges.check_available(endpoints)
    bridges.check_available(endpoints)
    bridges.check_available(endpoints)


def test_windows_wildcards_are_distinct_from_loopback_listeners_and_connections():
    lines = [
        b"TCP 0.0.0.0:1234 0.0.0.0:0 LISTENING 10",
        b"TCP [::]:9876 [::]:0 LISTENING 21",
        b"TCP 127.0.0.2:1235 0.0.0.0:0 LISTENING 32",
        b"TCP 127.0.0.1:1236 127.0.0.1:25900 ESTABLISHED 43",
        b"UDP 0.0.0.0:1237 *:* 54",
    ]
    assert set(bridges.wildcard_ports(lines)) == {1234, 9876}


@pytest.fixture
def blender(tmp_path, monkeypatch):
    prefs = SimpleNamespace(bind_address="localhost", allow_remote_connections=False)
    scene = SimpleNamespace(blendermcp_port=9876)
    settings = SimpleNamespace(addons={"blender_mcp": SimpleNamespace(preferences=prefs)})
    original = tmp_path / "userpref.blend"
    original.write_bytes(b"original")
    def save():
        original.write_text(prefs.bind_address)
        return {"FINISHED"}
    app = SimpleNamespace(
        context=SimpleNamespace(preferences=settings, scene=scene),
        types=SimpleNamespace(),
        utils=SimpleNamespace(user_resource=lambda _: str(tmp_path)),
        ops=SimpleNamespace(wm=SimpleNamespace(save_userpref=save)),
    )
    monkeypatch.setitem(configure_blender.bridges, "check_available", lambda _: None)
    return app, prefs, original


def test_apply_backs_up_once_and_preserves_scene(blender):
    app, prefs, original = blender
    configure_blender.configure(app)
    configure_blender.configure(app)
    assert original.read_text() == prefs.bind_address == "127.0.0.2"
    assert original.with_suffix(".blend.before-dual-loopback").read_bytes() == b"original"
    assert app.context.scene.blendermcp_port == 9876
    assert not prefs.allow_remote_connections


def test_save_failure_restores_bind_and_keeps_backup(blender):
    app, prefs, original = blender
    app.ops.wm.save_userpref = lambda: {"CANCELLED"}
    with pytest.raises(RuntimeError, match="save"):
        configure_blender.configure(app)
    assert prefs.bind_address == "localhost"
    assert original.with_suffix(".blend.before-dual-loopback").read_bytes() == b"original"


@pytest.mark.parametrize("reason", ["remote", "custom", "port", "running", "backup", "busy"])
def test_refuse_unsafe_changes(blender, monkeypatch, reason):
    app, prefs, original = blender
    if reason == "remote":
        prefs.allow_remote_connections = True
    if reason == "custom":
        prefs.bind_address = "127.0.0.3"
    if reason == "port":
        app.context.scene.blendermcp_port += 1
    if reason == "running":
        app.types.blendermcp_server = object()
    if reason == "backup":
        original.with_suffix(".blend.before-dual-loopback").touch()
    if reason == "busy":
        def conflict(_):
            raise RuntimeError("unavailable")
        monkeypatch.setitem(configure_blender.bridges, "check_available", conflict)
    before = vars(prefs).copy()
    with pytest.raises((RuntimeError, FileExistsError)):
        configure_blender.configure(app)
    assert vars(prefs) == before
    assert original.read_bytes() == b"original"
