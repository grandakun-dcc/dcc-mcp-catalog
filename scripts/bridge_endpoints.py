"""Plan local DCC sockets without editing an MCP client or either DCC."""

import argparse
import json
import os
import socket
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path

LOCAL = "127.0.0.1"
DEFAULT_PORT = 9876
BLENDER_DUAL_PORT = 9877


def plan(app="both", blender_port=None):
    if app not in ("both", "blender", "zbrush"):
        raise ValueError("Unknown DCC")
    if app == "zbrush" and blender_port is not None:
        raise ValueError("A Blender port requires Blender")
    if blender_port is None:
        blender_port = BLENDER_DUAL_PORT if app == "both" else DEFAULT_PORT
    if not 1024 <= blender_port <= 65535:
        raise ValueError("Blender requires a port from 1024 through 65535")
    if app == "both" and blender_port == DEFAULT_PORT:
        raise ValueError("Port 9876 is reserved for ZBrush when both are installed")
    result = {}
    if app != "blender":
        result["zbrush"] = {
            "host": LOCAL, "port": DEFAULT_PORT,
            "env": {"ZBRUSH_BRIDGE_HOST": LOCAL, "ZBRUSH_BRIDGE_PORT": str(DEFAULT_PORT)},
        }
    if app != "zbrush":
        result["blender"] = {
            "host": LOCAL, "port": blender_port,
            "args": ["--host", LOCAL, "--port", str(blender_port)],
        }
    return result


def wildcard_ports(lines):
    # Numeric addresses and the empty TCP peer avoid localized state names.
    for line in lines:
        row = line.split()
        if len(row) < 4 or row[0] != b"TCP" or row[2] not in (b"0.0.0.0:0", b"[::]:0"):
            continue
        host, _, port = row[1].rpartition(b":")
        if host in (b"0.0.0.0", b"[::]") and port.isdigit():
            yield int(port)


def check_available(endpoints):
    """Hold every bind until all have succeeded. Never contact a foreign listener."""
    with ExitStack() as stack:
        for name, settings in endpoints.items():
            address = settings["host"], settings["port"]
            label = f"{name} {address[0]}:{address[1]}"
            try:
                s = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_STREAM))
                if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                s.bind(address)
                s.listen(1)
            except OSError as exc:
                raise RuntimeError(f"Unavailable {label} ({exc}). Check the owner "
                                   "and loopback support before configuring clients.") from exc
        if sys.platform == "win32":
            # Winsock may allow a specific bind alongside a wildcard listener.
            netstat = Path(os.environ["SystemRoot"]) / "System32" / "netstat.exe"
            try:
                table = subprocess.check_output(
                    [str(netstat), "-ano"], timeout=10, creationflags=subprocess.CREATE_NO_WINDOW
                )
            except (OSError, subprocess.SubprocessError) as exc:
                raise RuntimeError("Cannot check Windows wildcard listeners") from exc
            blocked = set(wildcard_ports(table.splitlines()))
            addresses = {row[1] for line in table.splitlines()
                         if len(row := line.split()) >= 4 and row[0] == b"TCP"}
            for name, settings in endpoints.items():
                if f"{settings['host']}:{settings['port']}".encode() not in addresses:
                    raise RuntimeError(f"Cannot confirm Windows listener for {name}")
                if settings["port"] in blocked:
                    raise RuntimeError(f"Wildcard listener conflicts with {name} "
                                       f"{settings['host']}:{settings['port']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", choices=("both", "blender", "zbrush"), default="both")
    parser.add_argument("--blender-port", type=int,
                        help="Explicit fallback on 127.0.0.1, also set it in the scene")
    parser.add_argument("--check", action="store_true",
                        help="Test simultaneous binds before starting the selected DCCs")
    args = parser.parse_args()
    try:
        endpoints = plan(args.app, args.blender_port)
        if args.check:
            check_available(endpoints)
    except (ValueError, RuntimeError) as exc:
        parser.error(str(exc))
    print(json.dumps(endpoints))
