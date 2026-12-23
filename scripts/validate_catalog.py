from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Iterable
from importlib import metadata
from pathlib import Path
from typing import Any

import yaml

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib


ENTRY_POINT_GROUP = "grandakun.maya_mcp.extensions"
DISABLED_EXTENSIONS_ENV = "DCC_MAYA_DISABLED_EXTENSIONS"
_COMMIT_PATTERN = re.compile(r"^[0-9a-f]{7,40}$")
_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


class CatalogError(ValueError):
    pass


def load_catalog(path: str | Path) -> dict[str, Any]:
    with Path(path).open("r", encoding="utf-8") as stream:
        data = yaml.safe_load(stream)
    if not isinstance(data, dict):
        raise CatalogError("catalog root must be a mapping")
    return data


def _require_mapping(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key)
    if not isinstance(value, dict):
        raise CatalogError(f"{key} must be a mapping")
    return value


def _require_list(data: dict[str, Any], key: str) -> list[Any]:
    value = data.get(key, [])
    if not isinstance(value, list):
        raise CatalogError(f"{key} must be a list")
    return value


def _validate_schema(data: dict[str, Any], label: str) -> None:
    if data.get("schema_version") != 1:
        raise CatalogError(f"{label} schema_version must be 1")


def _extension_tools(extension: dict[str, Any]) -> list[str]:
    return [*extension["tool_names"], *extension["compatibility_aliases"]]


def combined_tool_count(data: dict[str, Any], server_id: str) -> int:
    servers = {item["id"]: item for item in data.get("servers", [])}
    base_tools = servers.get(server_id, {}).get("tools")
    if not isinstance(base_tools, int):
        raise CatalogError(f"{server_id}: base tool count is unavailable")
    return base_tools + sum(
        len(_extension_tools(item))
        for item in data.get("extensions", [])
        if item.get("extends") == server_id
    )


def validate_catalog(
    data: dict[str, Any],
    compatibility_data: dict[str, Any] | None = None,
    releases_data: dict[str, Any] | None = None,
) -> list[str]:
    _validate_schema(data, "catalog")
    servers = _require_list(data, "servers")
    extensions = _require_list(data, "extensions")
    legacy_repositories = _require_list(data, "legacy_repositories")

    ids: set[str] = set()
    repositories: set[str] = set()
    server_by_id: dict[str, dict[str, Any]] = {}
    extension_by_id: dict[str, dict[str, Any]] = {}

    for item in [*servers, *extensions, *legacy_repositories]:
        if not isinstance(item, dict):
            raise CatalogError("catalog entries must be mappings")
        item_id = item.get("id")
        if not isinstance(item_id, str) or not item_id:
            raise CatalogError("every entry requires a non-empty id")
        if item_id in ids:
            raise CatalogError(f"duplicate id: {item_id}")
        ids.add(item_id)

        repository = item.get("repository")
        if not isinstance(repository, str) or repository.count("/") != 1:
            raise CatalogError(f"{item_id}: repository must be owner/name")
        if repository in repositories:
            raise CatalogError(f"duplicate repository: {repository}")
        repositories.add(repository)
        if item.get("visibility") not in {"public", "private"}:
            raise CatalogError(f"{item_id}: visibility must be public or private")

    clients: set[str] = set()
    for server in servers:
        server_id = server["id"]
        server_by_id[server_id] = server
        client = server.get("client")
        if not isinstance(client, str) or not client or client in clients:
            raise CatalogError(f"{server_id}: missing or duplicate client")
        clients.add(client)
        for field in ("setup_requires", "verify"):
            values = _require_list(server, field)
            if not values or not all(isinstance(value, str) and value for value in values):
                raise CatalogError(f"{server_id}: missing or invalid {field}")
        if len(server["verify"]) != 2 or len(set(server["verify"])) != 2:
            raise CatalogError(f"{server_id}: provide two distinct verification tools")
        if server.get("kind") not in {"owned", "fork"}:
            raise CatalogError(f"{server_id}: kind must be owned or fork")
        if server.get("kind") == "fork" and not server.get("upstream"):
            raise CatalogError(f"{server_id}: fork requires upstream")
        if not isinstance(server.get("version"), str):
            raise CatalogError(f"{server_id}: missing version")

    all_tool_names: set[str] = set()
    required_extension_fields = (
        "extension_id",
        "extends",
        "adapter_package",
        "adapter_version",
        "auto_enable_when_installed",
        "entry_point",
        "tool_names",
        "compatibility_aliases",
    )
    for extension in extensions:
        extension_id = extension["id"]
        extension_by_id[extension_id] = extension
        for field in required_extension_fields:
            if field not in extension:
                raise CatalogError(f"{extension_id}: missing {field}")
        if extension["extends"] != "dcc_maya":
            raise CatalogError(f"{extension_id}: must extend dcc_maya")
        if extension["extends"] not in server_by_id:
            raise CatalogError(
                f"{extension_id}: unknown base server: {extension['extends']}"
            )
        if extension["auto_enable_when_installed"] is not True:
            raise CatalogError(f"{extension_id}: must auto-enable when installed")
        if not isinstance(extension["adapter_package"], str) or not extension[
            "adapter_package"
        ]:
            raise CatalogError(f"{extension_id}: adapter_package must be non-empty")
        if not isinstance(extension["adapter_version"], str) or not extension[
            "adapter_version"
        ]:
            raise CatalogError(f"{extension_id}: adapter_version must be non-empty")

        entry_point = extension["entry_point"]
        if not isinstance(entry_point, dict):
            raise CatalogError(f"{extension_id}: entry_point must be a mapping")
        if entry_point.get("group") != ENTRY_POINT_GROUP:
            raise CatalogError(f"{extension_id}: invalid Entry Point group")
        if entry_point.get("name") != extension["extension_id"]:
            raise CatalogError(
                f"{extension_id}: Entry Point name must match extension_id"
            )
        if not isinstance(entry_point.get("value"), str) or not entry_point["value"]:
            raise CatalogError(f"{extension_id}: Entry Point value must be non-empty")

        for field in ("tool_names", "compatibility_aliases"):
            names = extension[field]
            if not isinstance(names, list) or any(
                not isinstance(name, str) or not name for name in names
            ):
                raise CatalogError(f"{extension_id}: {field} must be tool names")
        for name in _extension_tools(extension):
            if name in all_tool_names:
                raise CatalogError(f"duplicate tool name: {name}")
            all_tool_names.add(name)

    for legacy in legacy_repositories:
        legacy_id = legacy["id"]
        if legacy.get("visibility") != "private":
            raise CatalogError(f"{legacy_id}: legacy repository must stay private")
        if legacy.get("role") != "migration_rollback":
            raise CatalogError(f"{legacy_id}: role must be migration_rollback")
        if legacy.get("archive_allowed") is not False:
            raise CatalogError(f"{legacy_id}: archive_allowed must be false")
        baseline = legacy.get("baseline_commit")
        if not isinstance(baseline, str) or not re.fullmatch(r"[0-9a-f]{40}", baseline):
            raise CatalogError(f"{legacy_id}: baseline_commit must be a full SHA")

    if compatibility_data is not None:
        _validate_schema(compatibility_data, "compatibility")
        compatibility = _require_mapping(compatibility_data, "compatibility")
        for server_id, server in server_by_id.items():
            item = compatibility.get(server_id)
            if not isinstance(item, dict):
                raise CatalogError(f"{server_id}: missing compatibility entry")
            if item.get("server_version") != server["version"]:
                raise CatalogError(
                    f"{server_id}: compatibility server_version must equal {server['version']}"
                )
        for extension_id, extension in extension_by_id.items():
            item = compatibility.get(extension_id)
            if not isinstance(item, dict):
                raise CatalogError(f"{extension_id}: missing compatibility entry")
            if item.get("base_server") != extension["extends"]:
                raise CatalogError(
                    f"{extension_id}: compatibility base_server must equal {extension['extends']}"
                )
            if item.get("adapter_version") != extension["adapter_version"]:
                raise CatalogError(
                    f"{extension_id}: compatibility adapter_version must equal "
                    f"{extension['adapter_version']}"
                )

    if releases_data is not None:
        _validate_schema(releases_data, "releases")
        releases = _require_mapping(releases_data, "releases")
        for server_id, server in server_by_id.items():
            item = releases.get(server_id)
            if not isinstance(item, dict):
                raise CatalogError(f"{server_id}: missing release lock")
            if item.get("version") != server["version"]:
                raise CatalogError(
                    f"{server_id}: release version must equal {server['version']}"
                )
            commit = item.get("commit")
            if commit is None:
                raise CatalogError(f"{server_id}: missing release commit")
            if not isinstance(commit, str) or not _COMMIT_PATTERN.fullmatch(commit):
                raise CatalogError(f"{server_id}: invalid release commit")
        for extension_id, extension in extension_by_id.items():
            item = releases.get(extension_id)
            if not isinstance(item, dict):
                raise CatalogError(f"{extension_id}: missing release lock")
            if item.get("adapter_version") != extension["adapter_version"]:
                raise CatalogError(
                    f"{extension_id}: release adapter_version must equal "
                    f"{extension['adapter_version']}"
                )
            commit = item.get("commit")
            if commit is None:
                raise CatalogError(f"{extension_id}: missing release commit")
            if not isinstance(commit, str) or not _COMMIT_PATTERN.fullmatch(commit):
                raise CatalogError(f"{extension_id}: invalid release commit")
            if extension_id == "maya_hairpin":
                if not isinstance(item.get("asset"), str) or not item["asset"]:
                    raise CatalogError("maya_hairpin: release asset is required")
                sha256 = item.get("sha256")
                if not isinstance(sha256, str) or not _SHA256_PATTERN.fullmatch(sha256):
                    raise CatalogError("maya_hairpin: release sha256 must be 64 hex chars")

    return []


def inspect_installed_extensions(
    data: dict[str, Any],
    *,
    package_versions: dict[str, str] | None = None,
    entry_points: Iterable[Any] | None = None,
    disabled_ids: set[str] | None = None,
) -> list[str]:
    extensions = data.get("extensions", [])
    if package_versions is None:
        package_versions = {}
        for extension in extensions:
            package = extension["adapter_package"]
            try:
                package_versions[package] = metadata.version(package)
            except metadata.PackageNotFoundError:
                pass
    if entry_points is None:
        entry_points = metadata.entry_points(group=ENTRY_POINT_GROUP)
    if disabled_ids is None:
        disabled_ids = _disabled_ids(os.environ.get(DISABLED_EXTENSIONS_ENV, ""))

    entry_points_by_name = {entry.name: entry for entry in entry_points}
    errors: list[str] = []
    installed_tool_names: set[str] = set()
    for extension in extensions:
        extension_id = extension["extension_id"]
        package = extension["adapter_package"]
        expected_version = extension["adapter_version"]
        installed_version = package_versions.get(package)
        if installed_version is None:
            errors.append(f"{extension_id}: package {package} is not installed")
        elif installed_version != expected_version:
            errors.append(
                f"{extension_id}: installed version {installed_version}, "
                f"expected {expected_version}"
            )
        if extension_id in disabled_ids:
            errors.append(f"{extension_id}: disabled by {DISABLED_EXTENSIONS_ENV}")
            continue

        entry_point = entry_points_by_name.get(extension_id)
        if entry_point is None:
            errors.append(f"{extension_id}: Entry Point is missing")
            continue
        expected_value = extension["entry_point"]["value"]
        if entry_point.value != expected_value:
            errors.append(
                f"{extension_id}: Entry Point {entry_point.value}, expected {expected_value}"
            )
            continue
        try:
            factory = entry_point.load()
            descriptor = factory()
        except Exception as exc:  # noqa: BLE001 - installed extensions are isolated
            errors.append(f"{extension_id}: Entry Point load failed: {type(exc).__name__}")
            continue
        if descriptor.id != extension_id:
            errors.append(f"{extension_id}: descriptor id is {descriptor.id}")
        if descriptor.version != expected_version:
            errors.append(
                f"{extension_id}: descriptor version {descriptor.version}, "
                f"expected {expected_version}"
            )
        expected_tools = tuple(_extension_tools(extension))
        if tuple(descriptor.tool_names) != expected_tools:
            errors.append(f"{extension_id}: descriptor tool list does not match catalog")
        for tool_name in descriptor.tool_names:
            if tool_name in installed_tool_names:
                errors.append(f"duplicate installed tool name: {tool_name}")
            installed_tool_names.add(tool_name)
    return errors


def validate_workspace(
    data: dict[str, Any], releases_data: dict[str, Any], workspace_root: Path
) -> list[str]:
    errors: list[str] = []
    for extension in data.get("extensions", []):
        repository_name = extension["repository"].split("/", 1)[1]
        pyproject_path = workspace_root / repository_name / "integrations" / "mcp" / "pyproject.toml"
        if not pyproject_path.is_file():
            errors.append(f"{extension['extension_id']}: missing {pyproject_path}")
            continue
        with pyproject_path.open("rb") as stream:
            project = tomllib.load(stream).get("project", {})
        if project.get("name") != extension["adapter_package"]:
            errors.append(f"{extension['extension_id']}: adapter package name mismatch")
        if project.get("version") != extension["adapter_version"]:
            errors.append(f"{extension['extension_id']}: adapter package version mismatch")
        entry_points = project.get("entry-points", {}).get(ENTRY_POINT_GROUP, {})
        expected_entry = extension["entry_point"]
        if entry_points.get(expected_entry["name"]) != expected_entry["value"]:
            errors.append(f"{extension['extension_id']}: pyproject Entry Point mismatch")

    if not {"maya_xiaota", "maya_hairpin"} <= {ext["id"] for ext in data["extensions"]}:
        return errors
    hairpin_lock_path = workspace_root / "maya-tools-xiaota" / "hairpin.lock.yaml"
    if hairpin_lock_path.is_file():
        hairpin_lock = load_catalog(hairpin_lock_path)
        release = releases_data.get("releases", {}).get("maya_hairpin", {})
        for field in ("version", "asset", "sha256"):
            expected_field = "adapter_version" if field == "version" else field
            if hairpin_lock.get(field) != release.get(expected_field):
                errors.append(f"maya_hairpin: workspace lock {field} mismatch")
    else:
        errors.append(f"maya_hairpin: missing {hairpin_lock_path}")
    return errors


def _repository_rows(
    data: dict[str, Any], releases_data: dict[str, Any]
) -> list[tuple[str, str, str]]:
    releases = releases_data["releases"]
    return [
        (
            item["repository"],
            item["repository"].split("/", 1)[1],
            releases[item["id"]]["commit"],
        )
        for item in [*data.get("servers", []), *data.get("extensions", [])]
    ]


def _run_git_check(
    workspace_root: Path, repository_rows: list[tuple[str, str, str]]
) -> list[str]:
    errors: list[str] = []
    for repository, directory, locked_commit in repository_rows:
        path = workspace_root / directory
        if not path.is_dir():
            print(f"MISSING\t{repository}\t{path}")
            errors.append(f"{repository}: repository directory is missing")
            continue

        def git(*args):
            result = subprocess.run(["git", "-C", str(path), *args], capture_output=True,
                                    encoding="utf-8", errors="replace")
            return result.stdout.strip() if result.returncode == 0 else None

        top = git("rev-parse", "--show-toplevel")
        if not top or Path(top).resolve() != path.resolve():
            print(f"NOT_GIT\t{repository}\t{path}")
            errors.append(f"{repository}: directory is not a git repository")
            continue
        current = git("rev-parse", "HEAD")
        if not current or not current.startswith(locked_commit):
            errors.append(f"{repository}: revision does not match locked commit")
            print(f"DRIFT\t{repository}\t{current}\t{locked_commit}")
            continue
        if git("status", "--porcelain") != "":
            errors.append(f"{repository}: dirty or unreadable working tree")
            print(f"DIRTY\t{repository}")
            continue
        remote = git("remote", "get-url", "origin") or ""
        if remote.removesuffix(".git") not in {
            f"https://github.com/{repository}", f"git@github.com:{repository}",
            f"ssh://git@github.com/{repository}",
        }:
            errors.append(f"{repository}: unexpected origin")
            continue
        print(f"CLEAN\t{repository}\t{current}")
    return errors


def _package_present(name: str) -> bool:
    try:
        metadata.version(name)
        return True
    except metadata.PackageNotFoundError:
        return False


def select_catalog(
    data: dict[str, Any], targets: str | None = None, workspace: Path | None = None
) -> dict[str, Any]:
    """Select task dependencies or local checkouts after validating the full catalog."""
    items = [*data["servers"], *data["extensions"]]
    if targets is not None:
        aliases = {}
        for item in items:
            for name in (item["id"], item["id"].removeprefix("dcc_"),
                         item.get("client"), item.get("extension_id")):
                if name:
                    aliases[name] = item["id"]
        selected = set()
        for value in targets.split(","):
            name = value.strip().lower()
            if name not in aliases:
                raise CatalogError(f"unknown or empty target: {name!r}")
            selected.add(aliases[name])
    elif workspace is not None:
        selected = {item["id"] for item in items
                    if (workspace / item["repository"].split("/")[1]).exists()}
    else:
        return data

    selected.update(ext["extends"] for ext in data["extensions"] if ext["id"] in selected)
    return {**data, **{key: [item for item in data[key] if item["id"] in selected]
                       for key in ("servers", "extensions")}}


def _disabled_ids(value: str) -> set[str]:
    return {name.strip() for name in value.split(",") if name.strip()}


def _client_kind(command: str, args: list[str]) -> str | None:
    exe = Path(command).stem.lower()
    if exe.startswith("python"):
        if args[:2] == ["-m", "maya_mcp.server"]:
            return "maya"
        if args[:2] == ["-m", "substancepainter_mcp"]:
            return "painter"
    if exe == "node" and args and "photoshop-mcp" in args[0].lower():
        return "photoshop"
    return {
        "maya-mcp": "maya",
        "substancepainter-mcp": "painter",
        "mcp-for-blender": "blender",
        "zbrush-mcp": "zbrush",
        "toolbag-mcp": "toolbag",
    }.get(exe)


def _client_check(
    data: dict[str, Any], path: Path, installed_only: bool
) -> tuple[list[str], Path | None, set[str]]:
    """Read static settings only. Never execute commands or print client secrets."""
    with path.open("rb") as stream:
        entries = tomllib.load(stream).get("mcp_servers", {})
    if not isinstance(entries, dict):
        raise CatalogError("invalid mcp_servers table")
    errors = []
    disabled = os.environ.get(DISABLED_EXTENSIONS_ENV, "")
    maya_python = None
    for server in data["servers"]:
        key = server["client"]
        names = {key, server["id"], server["id"].removeprefix("dcc_")}
        matches = []
        for name, entry in entries.items():
            if not isinstance(entry, dict) or entry.get("enabled", True) is False:
                continue
            command = entry.get("command", "")
            args = entry.get("args", [])
            if (not isinstance(command, str) or not isinstance(args, list)
                    or not all(isinstance(arg, str) for arg in args)):
                if name in names:
                    errors.append(f"{key}: invalid command or args")
                continue
            kind = _client_kind(command, args)
            if name in names or kind == key:
                matches.append((entry, command, args, kind))
        if not matches and installed_only:
            continue
        if len(matches) != 1:
            errors.append(f"{key}: expected one enabled client entry, found {len(matches)}")
            continue
        entry, command, args, kind = matches[0]
        env = entry.get("env", {})
        executable = shutil.which(command) if command else None
        if (not executable or entry.get("url") or not isinstance(env, dict)
                or not isinstance(env.get(DISABLED_EXTENSIONS_ENV, ""), str)):
            errors.append(f"{key}: invalid stdio settings or executable unavailable")
            continue
        valid = kind == key
        if key == "photoshop":
            valid = (Path(command).stem.lower() == "node" and args
                     and Path(args[0]).is_file() and Path(args[0]).name == "index.js")
        elif key in {"painter", "zbrush"}:
            valid = valid and "serve" in args
        elif key == "maya":
            disabled = env.get(DISABLED_EXTENSIONS_ENV, disabled)
            if Path(command).stem.lower().startswith("python"):
                maya_python = Path(executable)
        if not valid:
            errors.append(f"{key}: check the launch command against the client template")
            continue
        print(f"CONFIGURED\t{key}")
    return errors, maya_python, _disabled_ids(disabled)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate the DCC MCP catalog")
    parser.add_argument("path", nargs="?", default="catalog/servers.yaml")
    parser.add_argument("--compatibility", default="catalog/compatibility.yaml")
    parser.add_argument("--releases", default="catalog/releases.lock.yaml")
    parser.add_argument("--workspace-root", type=Path)
    parser.add_argument("--check-installed", action="store_true")
    parser.add_argument("--list-repositories", action="store_true")
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--target", help="Comma-separated client, server or extension IDs")
    scope.add_argument("--installed-only", action="store_true")
    parser.add_argument("--client-config", type=Path, help="Check enabled Codex entries instead of sources")
    parser.add_argument("--plan", action="store_true", help="Print selected deployment metadata as JSON")
    args = parser.parse_args(argv)
    if args.client_config and (args.list_repositories or args.plan):
        parser.error("client configuration cannot be used to plan source checkouts")
    if args.client_config and args.workspace_root:
        parser.error("check workspace and client separately")
    if args.installed_only and args.workspace_root and not args.workspace_root.is_dir():
        parser.error("workspace inventory requires an existing directory")
    if args.installed_only and not (args.workspace_root or args.client_config):
        parser.error("--installed-only needs --workspace-root or --client-config")

    data = load_catalog(args.path)
    compatibility = load_catalog(args.compatibility)
    releases = load_catalog(args.releases)
    validate_catalog(data, compatibility, releases)
    data = select_catalog(data, args.target, args.workspace_root if args.installed_only else None)
    rows = _repository_rows(data, releases)
    if args.plan:
        print(json.dumps([
            {**item, "commit": releases["releases"][item["id"]]["commit"]}
            for item in [*data["servers"], *data["extensions"]]
        ]))
        return 0
    if args.list_repositories:
        for row in rows:
            print("\t".join(row))
        return 0

    errors: list[str] = []
    disabled = _disabled_ids(os.environ.get(DISABLED_EXTENSIONS_ENV, ""))
    if args.client_config:
        errors, maya_python, disabled = _client_check(data, args.client_config, args.installed_only)
        if args.check_installed and data["extensions"]:
            if maya_python is None or maya_python.absolute() != Path(sys.executable).absolute():
                if not args.installed_only:
                    errors.append("run adapter checks with the configured Maya MCP Python")
                else:
                    print("SKIP\tMaya adapters (no matching client Python)")
                data = {**data, "extensions": []}
    if args.workspace_root:
        errors.extend(_run_git_check(args.workspace_root, rows))
        errors.extend(validate_workspace(data, releases, args.workspace_root))
        if not rows:
            print("SKIP\tNo catalog checkouts in workspace")
    if args.check_installed and data["extensions"]:
        if args.installed_only:
            installed = {ep.name for ep in metadata.entry_points(group=ENTRY_POINT_GROUP)}
            extensions = []
            for item in data["extensions"]:
                name = item["extension_id"]
                if name in disabled:
                    print(f"SKIP\t{name} disabled")
                elif name in installed or _package_present(item["adapter_package"]):
                    extensions.append(item)
                else:
                    print(f"SKIP\t{name} not installed")
            data = {**data, "extensions": extensions}
        errors.extend(inspect_installed_extensions(data, disabled_ids=disabled))
        if not errors:
            for item in data["extensions"]:
                print(f"ADAPTER\t{item['extension_id']}\t{item['adapter_version']}")
    if errors:
        for error in errors:
            print(f"ERROR\t{error}", file=sys.stderr)
        return 1

    if args.client_config:
        print("Static client check complete. Live verification pending.")
    else:
        print(f"Catalog valid: {args.path}")
    if not args.client_config and any(item["id"] == "dcc_maya" for item in data["servers"]):
        print(f"Expected Maya tools for selection: {combined_tool_count(data, 'dcc_maya')}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (CatalogError, OSError, tomllib.TOMLDecodeError) as exc:
        sys.exit(f"ERROR\t{exc}")
