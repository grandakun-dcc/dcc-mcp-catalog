from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BOOTSTRAP = ROOT / "scripts" / "bootstrap.ps1"
DOCTOR = ROOT / "scripts" / "doctor.ps1"


def run_ps1(script: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["pwsh", "-NoProfile", "-File", str(script), *args],
        check=False,
        text=True,
        capture_output=True,
        encoding="utf-8",
    )


def test_bootstrap_dry_run_lists_all_new_maya_repositories(tmp_path):
    result = run_ps1(BOOTSTRAP, "-WorkspaceRoot", str(tmp_path), "-All", "-DryRun")

    assert result.returncode == 0, result.stderr
    assert "grandakun-dcc/maya-tools-xiaota" in result.stdout
    assert "grandakun-dcc/maya-tools-hairpin" in result.stdout
    assert "grandakun-dcc/maya-tools-openaigenmaya" in result.stdout
    assert "grandakun-dcc/maya-tools-openai-gen-maya" not in result.stdout
    assert "grandakun/xiaota" not in result.stdout
    assert "grandakun/HairPinMaya" not in result.stdout
    assert "grandakun/OpenAIGenMaya" not in result.stdout
    assert "grandakun-dcc/maya-mcp" in result.stdout
    assert "grandakun-dcc/zbrush-mcp" in result.stdout
    assert "CHECKOUT" in result.stdout
    line = next(row for row in result.stdout.splitlines() if row.startswith("BRIDGE_PLAN\t"))
    plan = json.loads(line.split("\t", 1)[1])
    assert plan["zbrush"]["port"] == 9877
    assert plan["blender"]["port"] == 9876
    assert plan["zbrush"]["plugin_env"]["DCC_MCP_ZBRUSH_SOCKET_PORT"] == "9877"
    assert plan["zbrush"]["host"] == plan["blender"]["host"] == "127.0.0.1"


def test_bootstrap_defaults_to_catalog_parent_directory():
    result = run_ps1(BOOTSTRAP, "-Target", "maya", "-DryRun")

    assert result.returncode == 0, result.stderr
    assert str(ROOT.parent / "maya-mcp") in result.stdout
    assert "D:\\Dev\\Grandakun-DCC" not in BOOTSTRAP.read_text(encoding="utf-8")
    assert "D:\\Dev\\Grandakun-DCC" not in DOCTOR.read_text(encoding="utf-8")


def test_doctor_fails_for_missing_repository(tmp_path):
    result = run_ps1(
        DOCTOR,
        "-WorkspaceRoot",
        str(tmp_path),
        "-Target", "maya",
        "-SkipInstalledExtensions",
    )

    assert result.returncode != 0
    assert "MISSING" in result.stdout


def test_bootstrap_rejects_file_as_workspace_root(tmp_path):
    target = tmp_path / "not-a-directory"
    target.write_text("occupied", encoding="utf-8")
    result = run_ps1(BOOTSTRAP, "-WorkspaceRoot", str(target), "-DryRun")
    assert result.returncode != 0
    assert "not a directory" in (result.stdout + result.stderr).lower()


def test_bootstrap_rejects_existing_non_git_repository_directory(tmp_path):
    (tmp_path / "maya-mcp").mkdir()
    result = run_ps1(BOOTSTRAP, "-WorkspaceRoot", str(tmp_path), "-Target", "maya", "-DryRun")
    assert result.returncode != 0
    assert "not a git repository" in result.stdout + result.stderr


def test_workspace_scripts_reject_invalid_git_metadata(tmp_path):
    (tmp_path / "maya-mcp" / ".git").mkdir(parents=True)
    result = run_ps1(BOOTSTRAP, "-WorkspaceRoot", str(tmp_path), "-Target", "maya", "-DryRun")
    assert result.returncode != 0
    assert "not a git repository" in result.stdout + result.stderr
    result = run_ps1(DOCTOR, "-WorkspaceRoot", str(tmp_path), "-SkipInstalledExtensions")
    assert result.returncode != 0
    assert "NOT_GIT\tgrandakun-dcc/maya-mcp\t" in result.stdout


def test_task_bootstrap_never_defaults_to_all(tmp_path):
    for args in [(), ("-Target", "typo"), ("-Target", "maya", "-All"),
                 ("-Target", "painter", "-InstallExtensions")]:
        result = run_ps1(BOOTSTRAP, "-WorkspaceRoot", str(tmp_path), *args, "-DryRun")
        assert result.returncode != 0
        assert "CLONE" not in result.stdout
    assert not list(tmp_path.iterdir())


def test_bootstrap_target_isolates_repositories_extensions_and_ports(tmp_path):
    def preview(target, *options):
        result = run_ps1(BOOTSTRAP, "-WorkspaceRoot", str(tmp_path),
                         "-Target", target, "-DryRun", *options)
        assert result.returncode == 0, result.stderr
        return result.stdout

    output = preview("photoshop")
    assert output.count("CLONE\t") == 1 and "photoshop-mcp-imt" in output
    assert "BRIDGE_PLAN" not in output
    output = preview("blender,painter")
    assert output.count("CLONE\t") == 2
    assert "9876" in output and "9877" not in output
    output = preview("hairpin,maya", "-InstallExtensions")
    assert output.count("INSTALL\t") == output.count("CLONE\t") == 2
    assert "maya-mcp" in output and "maya-tools-hairpin" in output
    assert "xiaota" not in output and "openaigenmaya" not in output
    assert not list(tmp_path.iterdir())


def test_doctor_inventory_skips_absent_repositories_but_all_is_strict(tmp_path):
    local = run_ps1(DOCTOR, "-WorkspaceRoot", str(tmp_path))
    assert local.returncode == 0 and "SKIP" in local.stdout
    strict = run_ps1(DOCTOR, "-WorkspaceRoot", str(tmp_path), "-All", "-SkipInstalledExtensions")
    assert strict.returncode != 0 and strict.stdout.count("MISSING\t") == 9


def test_doctor_client_checks_are_independent_of_checkouts(tmp_path):
    import sys

    config = tmp_path / "config.toml"
    entry = f"command = '{sys.executable}'\nargs = ['-m', 'maya_mcp.server']\n"
    config.write_text("[mcp_servers.custom]\n" + entry, encoding="utf-8")
    args = ("-ClientConfig", str(config), "-Target", "maya")
    result = run_ps1(DOCTOR, *args)
    assert result.returncode == 0 and "CONFIGURED\tmaya" in result.stdout
    assert "Live verification pending" in result.stdout
    config.write_text("[mcp_servers.custom]\n" + entry + "[mcp_servers.maya]\n" + entry,
                      encoding="utf-8")
    result = run_ps1(DOCTOR, *args)
    assert result.returncode != 0 and "found 2" in result.stderr
