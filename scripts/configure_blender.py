"""Opt in at Blender startup to the shared Blender/ZBrush loopback plan."""

import runpy
import sys
from pathlib import Path

bridges = runpy.run_path(str(Path(__file__).with_name("bridge_endpoints.py")))


def configure(bpy):
    target = bridges["plan"]()["blender"]
    ctx = bpy.context
    addon = ctx.preferences.addons.get("blender_mcp")
    if not addon or not hasattr(addon.preferences, "bind_address"):
        raise RuntimeError("Enable the catalog Blender add-on with Bind Address support first")
    prefs = addon.preferences
    if prefs.allow_remote_connections or prefs.bind_address not in (
        "localhost", "127.0.0.1", target["host"]
    ):
        raise RuntimeError("Review existing custom or remote listener settings manually")
    if ctx.scene.blendermcp_port != target["port"]:
        raise RuntimeError("Existing scene port differs from the dual plan")
    if getattr(bpy.types, "blendermcp_server", None) is not None:
        raise RuntimeError("Run at startup before the listener starts")
    bridges["check_available"]({"blender": target})
    if prefs.bind_address == target["host"]:
        return

    config = Path(bpy.utils.user_resource("CONFIG"))
    original = config / "userpref.blend"
    backup = config / "userpref.blend.before-dual-loopback"
    with original.open("rb") as source, backup.open("xb") as dest:
        dest.write(source.read())
    print(f"Blender preferences backed up to {backup}")
    old_host = prefs.bind_address
    try:
        prefs.bind_address = target["host"]
        if bpy.ops.wm.save_userpref() != {"FINISHED"}:
            raise RuntimeError("Could not save Blender preferences")
    except Exception:
        prefs.bind_address = old_host
        raise


if __name__ == "__main__":
    if "--" not in sys.argv or sys.argv[sys.argv.index("--") + 1:] != ["--apply-dual-loopback"]:
        raise RuntimeError("Explicit -- --apply-dual-loopback required")
    import bpy

    configure(bpy)
