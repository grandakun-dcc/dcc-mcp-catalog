import subprocess
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest
from validate_catalog import (
    CatalogError,
    _repository_rows,
    _run_git_check,
    combined_tool_count,
    inspect_installed_extensions,
    load_catalog,
    validate_catalog,
    validate_workspace,
    select_catalog,
    main,
)


@pytest.fixture
def valid_catalog():
    return {
        "schema_version": 1,
        "servers": [
            {
                "id": "dcc_maya",
                "client": "maya",
                "setup_requires": ["python", "git"],
                "verify": ["health.check", "scene.info"],
                "repository": "grandakun-dcc/maya-mcp",
                "visibility": "public",
                "kind": "fork",
                "upstream": "GimbalGoats/GG_MayaMCP",
                "version": "0.6.1",
                "tools": 71,
            },
            {
                "id": "dcc_zbrush",
                "client": "zbrush",
                "setup_requires": ["python", "git"],
                "verify": ["zbrush_session", "zbrush_scene"],
                "repository": "grandakun-dcc/zbrush-mcp",
                "visibility": "public",
                "kind": "owned",
                "version": "0.1.0-dev",
                "tools": 29,
            },
        ],
        "extensions": [
            {
                "id": "maya_xiaota",
                "extension_id": "xiaota",
                "repository": "grandakun-dcc/maya-tools-xiaota",
                "visibility": "private",
                "extends": "dcc_maya",
                "adapter_package": "maya-tools-xiaota-mcp",
                "adapter_version": "5.1.0",
                "auto_enable_when_installed": True,
                "entry_point": {
                    "group": "grandakun.maya_mcp.extensions",
                    "name": "xiaota",
                    "value": "xiaota_mcp.extension:get_extension",
                },
                "tool_names": ["xiaota_one"],
                "compatibility_aliases": [],
            }
        ],
        "legacy_repositories": [
            {
                "id": "legacy_xiaota",
                "repository": "grandakun/xiaota",
                "visibility": "private",
                "role": "migration_rollback",
                "baseline_commit": "663804d2d89377e8499dd6ace71420b3e196c3ba",
                "archive_allowed": False,
            }
        ],
    }


@pytest.fixture
def valid_compatibility():
    return {
        "schema_version": 1,
        "compatibility": {
            "dcc_maya": {"server_version": "0.6.1", "dcc_versions": ["2024"]},
            "dcc_zbrush": {
                "server_version": "0.1.0-dev",
                "dcc_versions": ["2027"],
            },
            "maya_xiaota": {
                "adapter_version": "5.1.0",
                "base_server": "dcc_maya",
                "dcc_versions": ["2024"],
            },
        },
    }


@pytest.fixture
def valid_releases():
    return {
        "schema_version": 1,
        "releases": {
            "dcc_maya": {"version": "0.6.1", "commit": "7c62dac"},
            "dcc_zbrush": {"version": "0.1.0-dev", "commit": "33159c4"},
            "maya_xiaota": {"adapter_version": "5.1.0", "commit": "42865d5"},
        },
    }


def test_valid_catalog_has_no_errors(
    valid_catalog, valid_compatibility, valid_releases
):
    assert validate_catalog(valid_catalog, valid_compatibility, valid_releases) == []
    assert combined_tool_count(valid_catalog, "dcc_maya") == 72


def test_blender_fork_is_in_bootstrap_with_verified_revision():
    root = Path(__file__).resolve().parents[1] / "catalog"
    data = load_catalog(root / "servers.yaml")
    compatibility = load_catalog(root / "compatibility.yaml")
    releases = load_catalog(root / "releases.lock.yaml")
    assert validate_catalog(data, compatibility, releases) == []
    server = next(s for s in data["servers"] if s["id"] == "dcc_blender")
    assert server["upstream"] == "ahujasid/mcp-for-blender"
    assert server["version"] == "2.7.0"
    assert server["transport"] == "stdio"
    assert (
        "grandakun-dcc/mcp-for-blender",
        "mcp-for-blender",
        "5ea1919d23dc34a5d06ca920d7d9874c365f704f",
    ) in _repository_rows(data, releases)


def test_repository_catalog_includes_photoshop():
    root = Path(__file__).resolve().parents[1]
    data = load_catalog(root / "catalog" / "servers.yaml")
    compatibility = load_catalog(root / "catalog" / "compatibility.yaml")
    releases = load_catalog(root / "catalog" / "releases.lock.yaml")

    assert validate_catalog(data, compatibility, releases) == []
    server = next(item for item in data["servers"] if item["id"] == "dcc_photoshop")
    assert server["repository"] == "grandakun-dcc/photoshop-mcp-imt"
    assert server["kind"] == "fork"
    assert (server["repository"], "photoshop-mcp-imt", releases["releases"]["dcc_photoshop"]["commit"]) in _repository_rows(data, releases)
    assert server["version"] == "1.0.0"
    assert server["tools"] == 11
    assert server["transport"] == "stdio"
    assert server["upstream"] == "Immersive-Media-Technologies/photoshop-mcp-imt"
    runtime = compatibility["compatibility"]["dcc_photoshop"]
    assert runtime["node_versions"] == [">=18"]
    assert "python_versions" not in runtime
    assert releases["releases"]["dcc_photoshop"]["commit"] == (
        "e31e3b60a2bd45429c2a1a5bb4fd2911a82699b5"
    )


def test_duplicate_ids_are_rejected(valid_catalog):
    data = deepcopy(valid_catalog)
    data["servers"].append(deepcopy(data["servers"][0]))

    with pytest.raises(CatalogError, match="duplicate id: dcc_maya"):
        validate_catalog(data)


def test_extension_requires_all_runtime_fields(valid_catalog):
    data = deepcopy(valid_catalog)
    del data["extensions"][0]["entry_point"]

    with pytest.raises(CatalogError, match="maya_xiaota: missing entry_point"):
        validate_catalog(data)


def test_extension_must_extend_maya_and_auto_enable(valid_catalog):
    data = deepcopy(valid_catalog)
    data["extensions"][0]["extends"] = "dcc_zbrush"

    with pytest.raises(CatalogError, match="must extend dcc_maya"):
        validate_catalog(data)

    data = deepcopy(valid_catalog)
    data["extensions"][0]["auto_enable_when_installed"] = False
    with pytest.raises(CatalogError, match="must auto-enable when installed"):
        validate_catalog(data)


def test_entry_point_name_must_match_extension_id(valid_catalog):
    data = deepcopy(valid_catalog)
    data["extensions"][0]["entry_point"]["name"] = "other"

    with pytest.raises(CatalogError, match="Entry Point name must match extension_id"):
        validate_catalog(data)


def test_duplicate_tool_names_are_rejected(valid_catalog):
    data = deepcopy(valid_catalog)
    second = deepcopy(data["extensions"][0])
    second.update(
        {
            "id": "maya_hairpin",
            "extension_id": "hairpin",
            "repository": "grandakun-dcc/maya-tools-hairpin",
            "adapter_package": "maya-tools-hairpin-mcp",
            "entry_point": {
                "group": "grandakun.maya_mcp.extensions",
                "name": "hairpin",
                "value": "hairpin_mcp.extension:get_extension",
            },
        }
    )
    data["extensions"].append(second)

    with pytest.raises(CatalogError, match="duplicate tool name: xiaota_one"):
        validate_catalog(data)


def test_release_and_compatibility_versions_must_match(
    valid_catalog, valid_compatibility, valid_releases
):
    releases = deepcopy(valid_releases)
    releases["releases"]["maya_xiaota"]["adapter_version"] = "5.0.0"

    with pytest.raises(CatalogError, match="release adapter_version must equal 5.1.0"):
        validate_catalog(valid_catalog, valid_compatibility, releases)

    compatibility = deepcopy(valid_compatibility)
    compatibility["compatibility"]["maya_xiaota"]["base_server"] = "missing"
    with pytest.raises(CatalogError, match="compatibility base_server must equal dcc_maya"):
        validate_catalog(valid_catalog, compatibility, valid_releases)


def test_every_installable_repository_requires_a_locked_commit(
    valid_catalog, valid_compatibility, valid_releases
):
    releases = deepcopy(valid_releases)
    del releases["releases"]["dcc_zbrush"]["commit"]

    with pytest.raises(CatalogError, match="dcc_zbrush: missing release commit"):
        validate_catalog(valid_catalog, valid_compatibility, releases)


def test_repository_rows_include_locked_commits(valid_catalog, valid_releases):
    assert _repository_rows(valid_catalog, valid_releases) == [
        ("grandakun-dcc/maya-mcp", "maya-mcp", "7c62dac"),
        ("grandakun-dcc/zbrush-mcp", "zbrush-mcp", "33159c4"),
        ("grandakun-dcc/maya-tools-xiaota", "maya-tools-xiaota", "42865d5"),
    ]


def test_git_check_rejects_revision_mismatch(tmp_path):
    repository = tmp_path / "repo"
    repository.mkdir()
    subprocess.run(["git", "init", str(repository)], check=True, capture_output=True)
    (repository / "file.txt").write_text("locked", encoding="utf-8")
    subprocess.run(["git", "-C", str(repository), "add", "file.txt"], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repository),
            "-c",
            "user.name=Catalog Tests",
            "-c",
            "user.email=catalog-tests@example.invalid",
            "commit",
            "-m",
            "test",
        ],
        check=True,
        capture_output=True,
    )

    errors = _run_git_check(
        tmp_path,
        [("grandakun-dcc/repo", "repo", "0" * 40)],
    )

    assert errors == ["grandakun-dcc/repo: revision does not match locked commit"]


def test_legacy_rollback_repository_cannot_be_archived(valid_catalog):
    data = deepcopy(valid_catalog)
    data["legacy_repositories"][0]["archive_allowed"] = True

    with pytest.raises(CatalogError, match="archive_allowed must be false"):
        validate_catalog(data)


def test_installed_extensions_check_package_entry_point_version_and_tools(valid_catalog):
    extension = SimpleNamespace(
        id="xiaota", version="5.1.0", tool_names=("xiaota_one",)
    )
    entry_point = SimpleNamespace(
        name="xiaota",
        value="xiaota_mcp.extension:get_extension",
        load=lambda: lambda: extension,
    )

    assert inspect_installed_extensions(
        valid_catalog,
        package_versions={"maya-tools-xiaota-mcp": "5.1.0"},
        entry_points=[entry_point],
        disabled_ids=set(),
    ) == []

    errors = inspect_installed_extensions(
        valid_catalog,
        package_versions={"maya-tools-xiaota-mcp": "5.0.0"},
        entry_points=[entry_point],
        disabled_ids={"xiaota"},
    )
    assert "xiaota: installed version 5.0.0, expected 5.1.0" in errors
    assert "xiaota: disabled by DCC_MAYA_DISABLED_EXTENSIONS" in errors


def test_task_metadata_and_adapter_selection():
    data = load_catalog(Path(__file__).resolve().parents[1] / "catalog/servers.yaml")
    maya = select_catalog(data, "maya")
    assert combined_tool_count(maya, "dcc_maya") == 71
    assert validate_workspace(maya, {}, Path(".")) == []
    subset = select_catalog(data, "xiaota, maya_xiaota,toolbag")
    assert [item["client"] for item in subset["servers"]] == ["maya", "toolbag"]
    assert combined_tool_count(subset, "dcc_maya") == 96
    assert combined_tool_count(data, "dcc_maya") == 106
    painter, = select_catalog(data, "painter")["servers"]
    assert painter["tools"] == 8 and painter["operations"]["workflow"] == 79
    assert "node" not in painter["setup_requires"]
    assert painter["verify"] == ["painter_status", "painter_observe"]
    for bad in ("", "legacy_xiaota", "maya,", "unknown"):
        with pytest.raises(CatalogError, match="unknown or empty"):
            select_catalog(data, bad)


def test_invalid_readiness_metadata_fails_validation(valid_catalog):
    valid_catalog["servers"][0]["verify"] = ["status", "status"]
    with pytest.raises(CatalogError, match="two distinct"):
        validate_catalog(valid_catalog)


def test_client_config_respects_disabled_adapters_and_aliases(tmp_path, monkeypatch, capsys):
    import sys

    root = Path(__file__).resolve().parents[1]
    monkeypatch.chdir(root)
    config = tmp_path / "client.toml"
    config.write_text(
        "[mcp_servers.maya]\n"
        f"command = '{sys.executable}'\nargs = ['-m','maya_mcp.server']\n"
        "env = {DCC_MAYA_DISABLED_EXTENSIONS='hairpin', OTHER='hidden-value'}\n"
        "[mcp_servers.dcc_maya]\nenabled = false\n"
        "[mcp_servers.painter]\ncommand = 'missing-command'\n", encoding="utf-8")
    args = ["--client-config", str(config), "--check-installed"]
    assert main(args + ["--target", "maya"]) == 0
    assert main(args + ["--target", "hairpin"]) == 1
    assert main(args + ["--target", "painter"]) == 1
    out, err = capsys.readouterr()
    assert "hairpin: disabled" in err
    assert "hidden-value" not in err + out
    config.write_text(config.read_text(encoding="utf-8").split("[mcp_servers.painter]")[0],
                      encoding="utf-8")
    assert main(args + ["--installed-only"]) == 0
    assert "SKIP\thairpin disabled" in capsys.readouterr().out


def test_inventory_and_plan_for_a_photoshop_only_workspace(tmp_path, monkeypatch, capsys):
    import json

    monkeypatch.chdir(Path(__file__).resolve().parents[1])
    (tmp_path / "photoshop-mcp-imt").mkdir()
    (tmp_path / "dcc-mcp-photoshop").mkdir()  # rollback copy
    args = ["--installed-only", "--workspace-root", str(tmp_path), "--plan"]
    assert main(args) == 0
    item, = json.loads(capsys.readouterr().out)
    assert item["client"] == "photoshop"
    assert item["setup_requires"] == ["node", "npm", "git"]
    assert item["verify"] == ["ps_get_state", "ps_get_layers"]
    assert len(item["commit"]) == 40
    assert main(["--target", "photoshop", "--plan"]) == 0
    assert json.loads(capsys.readouterr().out) == [item]
