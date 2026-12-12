param(
    [switch]$DryRun,
    [Parameter(Mandatory = $true)]
    [ValidateSet("production", "staging")]
    [string]$Environment
)

$ErrorActionPreference = "Stop"
$backend = $PSScriptRoot
$stage = Join-Path $env:TEMP ("agroverse-api-release-" + [guid]::NewGuid().ToString("N"))
$sourceConfigName = if ($Environment -eq "staging") { "wrangler.staging.jsonc" } else { "wrangler.jsonc" }
$sourceConfig = Join-Path $backend $sourceConfigName
$vendorSource = Join-Path $backend "python_modules_slim"
$optionalVendorSource = Join-Path $backend "python_modules"

if (-not (Test-Path (Join-Path $backend "app"))) { throw "Backend app directory is missing." }
if (-not (Test-Path (Join-Path $backend "worker.py"))) { throw "Worker entrypoint is missing." }
if (-not (Test-Path $sourceConfig)) { throw "Worker config '$sourceConfigName' is missing." }
if (-not (Test-Path $vendorSource)) { throw "Worker runtime package directory python_modules_slim is missing." }
if (-not (Test-Path $optionalVendorSource)) { throw "Run Pywrangler sync first; optional parser packages are missing." }

$sourceRoot = Join-Path $stage "src"
New-Item -ItemType Directory -Path $sourceRoot -Force | Out-Null
Copy-Item -LiteralPath (Join-Path $backend "app") -Destination (Join-Path $sourceRoot "app") -Recurse
Copy-Item -LiteralPath (Join-Path $backend "worker.py") -Destination (Join-Path $sourceRoot "worker.py")
Copy-Item -LiteralPath (Join-Path $backend "pyproject.toml") -Destination (Join-Path $stage "pyproject.toml")
if (Test-Path (Join-Path $backend ".wranglerignore")) {
    Copy-Item -LiteralPath (Join-Path $backend ".wranglerignore") -Destination (Join-Path $stage ".wranglerignore")
}
if (Test-Path (Join-Path $backend "pylock.toml")) {
    Copy-Item -LiteralPath (Join-Path $backend "pylock.toml") -Destination (Join-Path $stage "pylock.toml")
}
$stageModules = Join-Path $stage "python_modules"
Copy-Item -LiteralPath $vendorSource -Destination $stageModules -Recurse
# The ASK PDF renderer imports ReportLab lazily. Its Python distribution
# depends on Pillow (Pyodide wheel) and charset-normalizer.
$documentPackages = @("pypdf", "openpyxl", "et_xmlfile", "reportlab", "PIL", "charset_normalizer")
foreach ($package in $documentPackages) {
    $distribution = if ($package -eq "PIL") { "pillow" } else { $package }
    foreach ($pattern in @($package, "$distribution-*.dist-info")) {
        Get-ChildItem -LiteralPath $optionalVendorSource -Directory -Filter $pattern -ErrorAction SilentlyContinue |
            ForEach-Object { Copy-Item -LiteralPath $_.FullName -Destination $stageModules -Recurse -Force }
    }
}
foreach ($package in $documentPackages) {
    if (-not (Test-Path (Join-Path $stageModules $package))) { throw "Required document package '$package' is missing." }
}

$pillowRoot = Join-Path $stageModules "PIL"
if (-not (Test-Path -LiteralPath (Join-Path $pillowRoot "_imaging.cpython-314-wasm32-emscripten.so"))) {
    throw "Worker PDF support requires the CPython 3.14 Pyodide Pillow wheel."
}
foreach ($binary in Get-ChildItem -LiteralPath $pillowRoot -Recurse -File) {
    if ($binary.Extension -in @(".pyd", ".dll", ".dylib", ".so") -and
        $binary.Name -notlike "*.cpython-314-wasm32-emscripten.so") {
        throw "Incompatible native Pillow module in Worker package."
    }
}

$config = Get-Content -LiteralPath $sourceConfig -Raw | ConvertFrom-Json
if ($Environment -eq "staging" -and -not $DryRun) {
    $configText = Get-Content -LiteralPath $sourceConfig -Raw
    if ($configText -match '"id"\s*:\s*"0{31,}') {
        throw "Staging Hyperdrive IDs are placeholders. Create isolated Neon-connected Hyperdrive resources and replace both IDs before packaging."
    }
}
elseif ($Environment -eq "staging" -and $DryRun) {
    Write-Warning "Staging dry run: Hyperdrive IDs are placeholders, so deployment is intentionally not permitted."
}
$config.main = "src/worker.py"
$config | ConvertTo-Json -Depth 20 | Set-Content -LiteralPath (Join-Path $stage "wrangler.jsonc") -Encoding utf8

Push-Location -LiteralPath $stage
try {
    $versionOutput = uv run --project $stage --python 3.14.2 pywrangler --version
    if ($LASTEXITCODE -ne 0) { throw "Could not initialize Pywrangler in the staging directory." }
    $versionMatch = [regex]::Match(($versionOutput -join "`n"), "version\s+([^\s]+)")
    if (-not $versionMatch.Success) { throw "Could not determine the Pywrangler version." }
    $pywranglerVersion = $versionMatch.Groups[1].Value
    Write-Output "Using Pywrangler $pywranglerVersion"

    # Pywrangler's Windows Pyodide sync currently fails during interpreter
    # inspection; the already vendored wheels are used and timestamped here.
    New-Item -ItemType Directory -Path (Join-Path $stage ".venv-workers") -Force | Out-Null
    Set-Content -LiteralPath (Join-Path $stage "python_modules/.synced") -Value $pywranglerVersion -NoNewline
    Set-Content -LiteralPath (Join-Path $stage ".venv-workers/.synced") -Value $pywranglerVersion -NoNewline

    $deployArgs = @("deploy", "--keep-vars")
    if ($DryRun) { $deployArgs += "--dry-run" }
    uv run --project $stage --python 3.14.2 pywrangler @deployArgs
    if ($LASTEXITCODE -ne 0) { throw "Pywrangler deployment command failed." }
}
finally {
    Pop-Location
}
