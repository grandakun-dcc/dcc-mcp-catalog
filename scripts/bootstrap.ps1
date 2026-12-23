param(
    [string]$WorkspaceRoot,
    [string]$Python = "python",
    [switch]$InstallExtensions,
    [switch]$DryRun,
    [switch]$CheckBridgePorts,
    [string[]]$Target,
    [switch]$All
)

$ErrorActionPreference = "Stop"
$catalogRoot = Split-Path -Parent $PSScriptRoot
if ([string]::IsNullOrWhiteSpace($WorkspaceRoot)) {
    $WorkspaceRoot = Split-Path -Parent $catalogRoot
}
$validator = Join-Path $PSScriptRoot "validate_catalog.py"
$servers = Join-Path $catalogRoot "catalog\servers.yaml"
$compatibility = Join-Path $catalogRoot "catalog\compatibility.yaml"
$releases = Join-Path $catalogRoot "catalog\releases.lock.yaml"

function Test-GitRepository {
    param([string]$Path)

    try {
        $inside = (& git -C $Path rev-parse --is-inside-work-tree 2>$null)
        return $LASTEXITCODE -eq 0 -and (($inside -join "").Trim() -eq "true")
    }
    catch {
        return $false
    }
}

if (Test-Path -LiteralPath $WorkspaceRoot -PathType Leaf) {
    throw "Workspace root is not a directory: $WorkspaceRoot"
}

if ($All -and $PSBoundParameters.ContainsKey('Target')) {
    throw "Specify either -Target or -All"
}
$selection = @()
if (-not $All) {
    if (-not $Target) { throw "Choose -Target (for example photoshop or maya,xiaota) or explicitly use -All" }
    $selection = @("--target", ($Target -join ","))
}
$json = & $Python $validator $servers --compatibility $compatibility --releases $releases --plan @selection
if ($LASTEXITCODE -ne 0) { throw "Catalog validation failed" }
$items = @($json | ConvertFrom-Json)
if ($InstallExtensions -and "dcc_maya" -notin $items.id) {
    throw "-InstallExtensions requires a Maya target"
}

# Never reserve ports for an unrelated DCC.
$bridges = @($items | Where-Object { $_.client -in "blender", "zbrush" })
if ($bridges.Count) {
    $app = if ($bridges.Count -eq 2) { "both" } else { $bridges[0].client }
    $planArgs = @("--app", $app)
    if ($CheckBridgePorts -and -not $DryRun) { $planArgs += "--check" }
    $bridgePlan = & $Python (Join-Path $PSScriptRoot "bridge_endpoints.py") @planArgs
    if ($LASTEXITCODE -ne 0) { throw "DCC bridge preflight failed" }
    Write-Output "BRIDGE_PLAN`t$bridgePlan"
}

$packages = @()
foreach ($item in $items) {
    $repository = $item.repository
    $name = $repository.Split('/')[1]
    $commit = $item.commit
    $path = Join-Path $WorkspaceRoot $name
    if ($item.id -eq "dcc_maya") { $packages += $path }
    if ($item.extends -eq "dcc_maya") { $packages += Join-Path $path "integrations/mcp" }

    if (Test-Path -LiteralPath $path) {
        if (-not (Test-Path -LiteralPath (Join-Path $path ".git")) -or -not (Test-GitRepository -Path $path)) {
            throw "Repository directory exists but is not a git repository: $path"
        }
        $origin = & git -C $path remote get-url origin
        if ($LASTEXITCODE -ne 0 -or $origin -notin @(
            "https://github.com/$repository.git", "https://github.com/$repository",
            "git@github.com:$repository.git", "git@github.com:$repository",
            "ssh://git@github.com/$repository.git"
        )) { throw "Unexpected origin for $repository" }
        $changes = & git -C $path status --porcelain
        if ($LASTEXITCODE -ne 0 -or $changes) {
            throw "Repository has local changes: $path"
        }
        Write-Output "EXISTS`t$repository`t$path"
        if (-not $DryRun) {
            & git -C $path fetch origin
            if ($LASTEXITCODE -ne 0) {
                throw "Failed to fetch $repository"
            }
        }
    }
    else {
        Write-Output "CLONE`t$repository`t$path"
        if (-not $DryRun) {
            New-Item -ItemType Directory -Force -Path $WorkspaceRoot | Out-Null
            & git clone --no-checkout "https://github.com/$repository.git" $path
            if ($LASTEXITCODE -ne 0) {
                throw "Failed to clone $repository"
            }
        }
    }

    Write-Output "CHECKOUT`t$repository`t$commit"
    if (-not $DryRun) {
        & git -C $path cat-file -e "$commit`^{commit}"
        if ($LASTEXITCODE -ne 0) {
            throw "Locked commit is unavailable for $repository`: $commit"
        }
        & git -C $path checkout --detach $commit
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to checkout locked commit for $repository`: $commit"
        }
    }
}

if ($InstallExtensions) {
    foreach ($package in $packages) {
        Write-Output "INSTALL`t$package"
        if (-not $DryRun) {
            if (Get-Command uv -ErrorAction SilentlyContinue) {
                & uv pip install --python $Python -e $package
            }
            else {
                & $Python -m pip install -e $package
            }
            if ($LASTEXITCODE -ne 0) {
                throw "Failed to install $package"
            }
        }
    }
}
