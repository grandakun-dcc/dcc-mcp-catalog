# Grandakun DCC MCP Catalog

Public source of truth for the DCC MCP repositories maintained under
`grandakun-dcc`.

The current catalog covers Maya, ZBrush, Substance 3D Painter, Marmoset
Toolbag, Blender, and Photoshop. Use the standalone Node.js server from
[`grandakun-dcc/photoshop-mcp-imt`](https://github.com/grandakun-dcc/photoshop-mcp-imt)
over stdio. Register the built `dist/index.js` entry as `photoshop`. The catalog
counts 11 tools with `PS_MCP_FACADE=1` and `PS_MCP_UXP=1`, or 10 without UXP.
This setup requires no shared gateway.

## Choose a task scope

The agent chooses the smallest set of hosts that can preserve the source and
deliver the requested result. Honor an explicit host and project rules first.
Reuse an available session when compatible. Each selected MCP server runs
independently over stdio. The catalog supplies versions, dependencies and
read-only checks. It does not route traffic, launch applications or control
client prewarming.

Use PowerShell from this repository and a Python environment with PyYAML
(`python -m pip install -e .` for the catalog, Python 3.11 recommended).
Use `-Python` to select a different interpreter. The catalog helper has its
own dependencies. For instance, the Photoshop server itself needs Node.js.

| Scope | Command | What is checked |
| --- | --- | --- |
| Task | `.\scripts\doctor.ps1 -Target photoshop` | Only the selected sources and dependencies. Missing targets fail. |
| Local workspace | `.\scripts\doctor.ps1` | Present checkouts. Uninstalled or disabled optional adapters are skipped during package checks. |
| Release workspace | `.\scripts\doctor.ps1 -All` | All six source repositories and three private adapters, including installed packages and Entry Points. |
| Client | `.\scripts\doctor.ps1 -ClientConfig "$HOME\.codex\config.toml" -Target photoshop` | Enabled stdio entry, duplicate registrations, executable and launch arguments. No source checkout required. |

Client checks also support local inventory (omit `-Target`) or strict `-All`.
Use a target for acceptance because empty inventories are allowed. The client
check recognizes template commands under alternative names. Custom wrappers
need manual verification. Use the configured Maya MCP Python for adapter
checks. Use `-SkipInstalledExtensions` for source or configuration checks
without importing installed adapters. Check active client overrides and
perform the two read-only calls in `verify` against the intended scene before
reporting a connection. Tool counts describe the selected profile. Painter
exposes eight top-level tools, including access to 79 workflow operations.

Use a comma-separated list of `maya`, `painter`, `toolbag`, `blender`, `zbrush`
or `photoshop`. Extension IDs `xiaota`, `hairpin` and `openai_gen_maya` each
include Maya core. Catalog IDs are also accepted. The full metadata and
release lock are validated in every mode. CI checks all metadata and tests
without requiring private repositories or a running host.

```powershell
# JSON with selected repositories, locked commits, setup_requires and verify
python scripts/validate_catalog.py --target blender,painter --plan

# Preview selected source changes, then prepare only the missing task setup
.\scripts\bootstrap.ps1 -Target photoshop -DryRun
.\scripts\bootstrap.ps1 -Target photoshop
.\scripts\doctor.ps1 -Target photoshop
```

Bootstrap requires a target or an explicit `-All`. It prepares source checkouts.
Follow the locked repository instructions for the runtime, host plug-in and
client entry. Keep generated settings outside version control. Back up
Painter's installer-generated `mcp.json` outside the checkout and restore the
tracked template only after verifying the backup and local changes.

## Codex skills

Reusable public agent guidance is maintained separately in
`grandakun-dcc/dcc-codex-skills`. Keeping the skill collection separate
allows MCP server releases and agent instructions to version independently.

Install pinned skills from the collection tag rather than copying them from
this catalog:

```powershell
python "$env:USERPROFILE\.codex\skills\.system\skill-installer\scripts\install-skill-from-github.py" `
  --repo grandakun-dcc/dcc-codex-skills `
  --ref v1.1.0 `
  --path skills/dcc-mcp-connections
```

Atom project workflows, internal documentation references, and Perforce
guidance are intentionally excluded from this public catalog and public skill
collection.

## Client template

Use the [disabled Codex template](docs/codex-config.example.toml) as a
starting point. Replace placeholders with verified local paths, copying
Painter settings from its freshly generated `mcp.json`. Enable one server
at a time. Reuse an existing entry even when it has a different name.
Keep all Maya extensions under `dcc_maya`. Never commit personal settings
or credentials.

## Validate

```powershell
python -m pip install -e ".[dev]"
python -m pytest -q
python scripts/validate_catalog.py
```

Use `main` for active development. The [release lock](catalog/releases.lock.yaml)
pins a snapshot of all nine source repositories on their respective `main`
branches. Bootstrap checks out those exact commits for repeatable installs.
Future upstream merges do not silently change an existing deployment.

The current snapshot includes Blender 2.7.0, ZBrush 0.2.0 and the current
Painter installer and Maya adapters. Verification covered repository tests,
the installed Maya extensions, an isolated Blender add-on installation and
a simulated ZBrush host. The DCC versions in the compatibility file reflect
prior host coverage. Run read-only checks in the target DCCs before production
use. To restore the previous source set with the new port plan, use
[the port-only snapshot](https://github.com/grandakun-dcc/dcc-mcp-catalog/tree/e9230aa1a8f4f2b3fdbac8b050c7b8b7e7b1cdae).

## Upstream updates

The Maya, Substance Painter, Marmoset, Blender and Photoshop forks check their GitHub
parents daily at 19:37 UTC. In the fork, open **Actions → Sync upstream into main
→ Run workflow** and select the `main` branch. Nothing is sent to the parent.

| Mode | Behavior |
| --- | --- |
| `check` (manual default) | Build and test a candidate without publishing. |
| `sync` (scheduled default) | Skip if current. Otherwise test and publish only a clean merge. |
| `rollback` | Enter the full SHA of the current automated merge in `expected`. Verify the backup and restore the previous tree in a new commit. |
| `resume` | Enter the full SHA of the current rollback in `expected`. Retest the reverted tree with the latest upstream changes before publishing. |

Merge conflicts, changes to workflow files, and failed tests stop automatic
publication. Inspect the run logs, resolve conflicts in the fork, and rerun
`check`. Tests run without write access. The publisher recreates the tested
tree on a separate runner and atomically pushes a recovery branch
(`sync-backups/<run-id>-<attempt>`) and the merge commit. A concurrent change
to main blocks publication. Verify the remote refs before retrying any failed
post-push check.

Rollback is operator-triggered. Copy the 40-character fork main SHA from
GitHub. It must still be the automated merge itself. If there are later
commits, review a manual revert instead. Scheduled sync pauses while a
rollback commit is at the tip. Resume before making other changes if you
want to reapply that update. Keep backup branches while rollback is needed.

Treat fork main branches as integration branches. Test a candidate with its
DCC before updating the release lock. Syncing a fork does not change the
catalog lock or installed clients. ZBrush maintains its own server and
vendors a bridge snapshot. It does not use whole-repository sync.

## Photoshop migration

Bootstrap checks out the Photoshop fork into `photoshop-mcp-imt`. Run
`npm ci` and `npm run check` there with Node.js 22. Point the existing
`photoshop` client entry at that checkout's built `dist/index.js` after
verification. Keep the npm package name `dcc-mcp-photoshop`. Do not register
both copies. Existing installations can keep using the previous build until
migration. The [previous source snapshot](https://github.com/grandakun-dcc/dcc-mcp-photoshop/tree/4e007c94163e8538cc2f15835f5d14c707657904)
remains available for rollback.

## Blender

Bootstrap checks out [mcp-for-blender](https://github.com/grandakun-dcc/mcp-for-blender)
at the catalog commit. Use Python 3.10 or newer. From the workspace root,
install the locked checkout into a dedicated environment:

```powershell
uv venv .venv-blender
uv pip install --python .venv-blender/Scripts/python.exe ./mcp-for-blender
.\.venv-blender\Scripts\mcp-for-blender.exe install-addon
```

The command copies the bundled add-on without changing client settings.
Select an explicit `--addons-dir` if several Blender versions are installed.
Enable MCP for Blender in the target application and start its listener.
Register the installed `mcp-for-blender` executable once as a stdio server
and match its host and port to the add-on preferences.

## Blender and ZBrush

Use the same defaults for single and dual installations. Blender keeps its
upstream port. Grandakun ZBrush ships its own default in both components.
The addresses below are DCC plug-in sockets. Clients launch both MCP servers
over stdio.

| Application | DCC listener | MCP client configuration |
| --- | --- | --- |
| Blender | `127.0.0.1:9876` | `mcp-for-blender --host 127.0.0.1 --port 9876` |
| ZBrush | `127.0.0.1:9877` | `zbrush-mcp serve` with the matching v0.2.0 plug-in |

### Upgrade from the previous port assignment

1. Save work, stop the two listeners and back up the ZBrush bridge and
   startup files. Check availability before launching either DCC.

   ```powershell
   python scripts/bridge_endpoints.py --check
   # Or check as part of workspace installation
   pwsh -File scripts/bootstrap.ps1 -Target blender,zbrush -CheckBridgePorts
   ```

2. Follow the [ZBrush v0.2.0 instructions](https://github.com/grandakun-dcc/zbrush-mcp/tree/v0.2.0).
   Reinstall the server and replace the plug-in
   `third_party/dcc_mcp_zbrush_socket_bridge.py` in the active ZBrush Python
   directory. Preserve user content and one import block in `init.py`. The
   server installer does not update the plug-in. Remove old port overrides
   or update **both** `DCC_MCP_ZBRUSH_SOCKET_PORT` in the ZBrush launch
   environment and `ZBRUSH_BRIDGE_PORT` in the MCP client to `9877`.
   The packaged defaults need no environment variables.
3. In Blender set **Bind Address** to `127.0.0.1` with remote access off.
   Check the add-on preferences and client arguments. Older
   scenes may still select 9877. Restart the listeners and reload the client.
4. Verify listener owners, then check `get_addon_status` and `get_scene_info`
   against the expected Blender scene. Run `zbrush-mcp doctor --port 9877`
   for reachability. Verify the PID and endpoint via `zbrush_session`
   and the model via `zbrush_scene`. Stop on any identity mismatch.
5. To roll back, restore the previous server, matching plug-in, both client
   configurations and the previous Blender port together.

### Port checks and overrides

Bootstrap prints the JSON `BRIDGE_PLAN`. Dry runs only preview the plan.
The optional preflight treats running applications as occupied, releases
its sockets promptly and never modifies installed software. For just one
application use `--app blender` or `--app zbrush` with the Python command.

If a port is occupied, identify the owner. Use `--zbrush-port <port>` to
plan a free alternative for ZBrush. Apply `plugin_env` before launching
ZBrush and `env` to its MCP server. Use `--blender-port <port>` for a
verified custom Blender setup, matching the add-on preferences and the server's `args`.
Never use the same port for both, terminate another process or enable remote
access to bypass a collision.

## Maya extension workspace

Register a single Maya MCP server for all selected Maya tools. Installed Adapter
packages register through `grandakun.maya_mcp.extensions` and are enabled on the
next server start unless their extension ID is listed in
`DCC_MAYA_DISABLED_EXTENSIONS`.

```powershell
# Set $mayaPython to the existing Maya MCP Python with PyYAML.
# Show clone/fetch/checkout actions without changing the workspace.
pwsh -File scripts/bootstrap.ps1 -Target xiaota -DryRun

# Install Maya core and only the selected adapter in the Maya MCP Python.
pwsh -File scripts/bootstrap.ps1 -Target xiaota `
  -Python $mayaPython `
  -InstallExtensions

# Check the selected repositories, installed package and Entry Point.
pwsh -File scripts/doctor.ps1 -Target xiaota -Python $mayaPython
```

For a Windows Codex client, configure the installed Python with UTF-8 output:

```toml
[mcp_servers.dcc_maya]
command = 'C:\path\to\maya-runtime\Scripts\python.exe'
args = ["-m", "maya_mcp.server"]

[mcp_servers.dcc_maya.env]
PYTHONUTF8 = "1"
PYTHONIOENCODING = "utf-8"
```

Replace the Python path with the runtime used for installation. If Maya MCP
is already configured under another name, merge the environment values into
that entry instead of adding a second server. These settings prevent legacy
Windows code pages from producing startup output that fails UTF-8 decoding
and closes MCP initialization. Reload the MCP client after applying them.

Both scripts derive the workspace root from the parent directory of
`dcc-mcp-catalog`, so the complete workspace can be renamed or moved without
editing configuration. Pass `-WorkspaceRoot` only when managing a different
workspace. Bootstrap refuses repositories with local changes, fetches the
remote, and checks out the exact verified commit in detached-HEAD mode.

The Catalog derives the verified Maya combination as 71 base tools, 25 xiaota
tools, 2 HairPin tools plus 2 compatibility aliases, and 6 OpenAIGenMaya tools.
No handwritten `combined_tools` value is stored.

The private repositories `grandakun/xiaota`, `grandakun/HairPinMaya`, and
`grandakun/OpenAIGenMaya` are recorded only as migration rollback sources.
Bootstrap and doctor do not clone, fetch, install, archive, or otherwise modify
them. Their `main` branches remain fixed until local/P4V validation, rollback
rehearsal, and explicit owner confirmation are complete.
