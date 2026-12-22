# Grandakun DCC MCP Catalog

Public source of truth for the DCC MCP repositories maintained under
`grandakun-dcc`.

The current catalog covers Maya, ZBrush, Substance 3D Painter, Marmoset
Toolbag, Blender, and Photoshop. Use the standalone Node.js server from
[`grandakun-dcc/photoshop-mcp-imt`](https://github.com/grandakun-dcc/photoshop-mcp-imt)
over stdio. Register the built `dist/index.js` entry as `photoshop`. The catalog
counts 11 tools with `PS_MCP_FACADE=1` and `PS_MCP_UXP=1`, or 10 without UXP.
This setup requires no shared gateway.

## Codex skills

Reusable public agent guidance is maintained separately in
`grandakun-dcc/dcc-codex-skills`. Keeping the skill collection separate
allows MCP server releases and agent instructions to version independently.

Install pinned skills from the collection tag rather than copying them from
this catalog:

```powershell
python "$env:USERPROFILE\.codex\skills\.system\skill-installer\scripts\install-skill-from-github.py" `
  --repo grandakun-dcc/dcc-codex-skills `
  --ref v1.0.3 `
  --path skills/dcc-mcp-connections
```

Atom project workflows, internal documentation references, and Perforce
guidance are intentionally excluded from this public catalog and public skill
collection.

## Validate

```powershell
python -m pip install -e ".[dev]"
python -m pytest -q
python scripts/validate_catalog.py
```

`catalog/releases.lock.yaml` records only combinations that have been verified.
Do not point production configuration at an unpinned branch.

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
.\.venv-blender\Scripts\mcp-for-blender.exe setup
```

Register the installed `mcp-for-blender` executable once as a stdio server.
Before using it alongside ZBrush, match both the host and the port below.

## Blender and ZBrush

The stdio servers connect to separate local TCP bridges. The pinned versions
both default to port 9876. Keep standalone defaults and existing verified
custom configurations. For a fresh dual installation use these settings.

| Application | DCC listener | MCP client configuration |
| --- | --- | --- |
| ZBrush | `127.0.0.1:9876` | `zbrush-mcp serve` with default bridge settings |
| Blender | `127.0.0.2:9876` | `mcp-for-blender --host 127.0.0.2 --port 9876` |

From the catalog root, run the preflight **before starting either DCC**.
Bootstrap prints a JSON `BRIDGE_PLAN`. Its optional check runs before any
checkout. Dry runs only preview the plan. Neither command edits a client.

```powershell
python scripts/bridge_endpoints.py --check
# Or combine the check with workspace installation
pwsh -File scripts/bootstrap.ps1 -CheckBridgePorts
```

Use `--app blender` or `--app zbrush` with the Python command for a single
application. Checks release their sockets immediately. A running DCC will
also report occupied. Inspect the owner before continuing. On Windows the
check also rejects IPv4 and IPv6 wildcard listeners. Never expose a bridge
on all interfaces or terminate another process to free a port.

After add-on setup, set **Bind Address** in the Blender add-on preferences
to `127.0.0.2`, keep **Allow Remote Connections** off and check the scene's
MCP panel port is `9876`. Save preferences and restart the listener.
Alternatively, with Blender closed, launch the intended Blender version
once using the following command. Replace `blender` with its path as needed.

```powershell
blender --disable-autoexec --python-exit-code 1 --python scripts/configure_blender.py -- --apply-dual-loopback
```

This opt-in helper checks the Blender endpoint again, backs up
`userpref.blend` beside it as `userpref.blend.before-dual-loopback`, and
saves preferences with the new bind address. It refuses to overwrite a
backup, a custom address, remote settings or a different scene port.
It leaves project files and upstream source untouched. A saved scene may
select a different port on startup. Check the active socket after loading it.

Update the existing client entry with the plan's Blender `args`, check for
stale host or port overrides on both sides and reload the client. For
ZBrush match `ZBRUSH_BRIDGE_HOST` and `ZBRUSH_BRIDGE_PORT` to the plug-in's
`DCC_MCP_ZBRUSH_SOCKET_HOST` and `DCC_MCP_ZBRUSH_SOCKET_PORT`.

1. Confirm the listening addresses and owning processes, for example with
   `Get-NetTCPConnection -State Listen -LocalPort 9876` on Windows.
2. Check Blender with `get_addon_status` and `get_scene_info`. Verify the
   protocol version and expected scene.
3. Check `zbrush_session` for the expected PID and endpoint, then confirm
   the document with `zbrush_scene`. Stop on any identity mismatch.

If the second address is unavailable, choose a free port explicitly with
`python scripts/bridge_endpoints.py --check --blender-port <port>`.
Apply that plan manually to the Blender bind address, scene port and client.
No automatic port hopping occurs. To undo the dual setup, close Blender,
restore the previous bind address or the saved preferences and original
client arguments, then reload. Restoring the entire backup discards later
preference changes. Keep the two DCCs separate if their endpoints coincide.

## Maya extension workspace

`dcc_maya` is the only MCP server that agents configure. Installed Adapter
packages register through `grandakun.maya_mcp.extensions` and are enabled on the
next server start unless their extension ID is listed in
`DCC_MAYA_DISABLED_EXTENSIONS`.

```powershell
# Show clone/fetch/checkout actions without changing the workspace.
pwsh -File scripts/bootstrap.ps1 -DryRun

# Optionally install maya-mcp plus all three Adapters into an explicit Python.
pwsh -File scripts/bootstrap.ps1 `
  -Python <maya-mcp-python.exe> `
  -InstallExtensions

# Check repositories, locked versions/SHA256, installed packages and Entry Points.
pwsh -File scripts/doctor.ps1 `
  -Python <maya-mcp-python.exe>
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
