param(
    [string]$WorkspaceRoot,
    [string]$Python = "python",
    [switch]$SkipInstalledExtensions,
    [string[]]$Target,
    [switch]$All,
    [string]$ClientConfig
)

$ErrorActionPreference = "Stop"
$catalogRoot = Split-Path -Parent $PSScriptRoot
$arguments = @(
    (Join-Path $PSScriptRoot "validate_catalog.py"),
    (Join-Path $catalogRoot "catalog/servers.yaml"),
    "--compatibility", (Join-Path $catalogRoot "catalog/compatibility.yaml"),
    "--releases", (Join-Path $catalogRoot "catalog/releases.lock.yaml")
)
if ($PSBoundParameters.ContainsKey('Target')) {
    if ($All -or -not $Target) { throw "Specify a non-empty -Target or -All" }
    $arguments += @("--target", ($Target -join ","))
}
elseif (-not $All) {
    $arguments += "--installed-only"
}
if ($ClientConfig) {
    if ($WorkspaceRoot) { throw "Check -ClientConfig and -WorkspaceRoot separately" }
    $arguments += @("--client-config", $ClientConfig)
}
else {
    if (-not $WorkspaceRoot) { $WorkspaceRoot = Split-Path -Parent $catalogRoot }
    $arguments += @("--workspace-root", $WorkspaceRoot)
}
if (-not $SkipInstalledExtensions) { $arguments += "--check-installed" }
& $Python @arguments
exit $LASTEXITCODE
