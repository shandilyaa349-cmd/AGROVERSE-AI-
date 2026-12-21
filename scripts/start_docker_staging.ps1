param([switch]$CheckOnly)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $root '.env.docker-staging.local'
if (-not (Get-Command docker.exe -ErrorAction SilentlyContinue)) {
    throw 'Docker Engine and Compose are required. Install a free Docker Engine environment first.'
}
& docker.exe info --format '{{.ServerVersion}}' *> $null
if ($LASTEXITCODE -ne 0) { throw 'Docker daemon is unavailable. Start your local Docker Engine first.' }
& docker.exe compose version *> $null
if ($LASTEXITCODE -ne 0) { throw 'Docker Compose v2 is required.' }
if (-not (Test-Path -LiteralPath $envFile)) {
    if ($CheckOnly) { throw 'Local staging secrets have not been created yet.' }
    function New-LocalSecret {
        $bytes = New-Object byte[] 32
        $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
        try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
        return ([BitConverter]::ToString($bytes) -replace '-', '').ToLowerInvariant()
    }
    $lines = foreach ($name in @('LOCAL_STAGING_APP_PASSWORD','LOCAL_STAGING_ADMIN_PASSWORD','LOCAL_STAGING_JWT_SECRET','LOCAL_STAGING_VAULT_SECRET')) {
        "$name=$(New-LocalSecret)"
    }
    [System.IO.File]::WriteAllLines($envFile, [string[]]$lines, [System.Text.Encoding]::ASCII)
}
Push-Location $root
try {
    & docker.exe compose --env-file $envFile -f docker-compose.local-staging.yml config --quiet
    if ($LASTEXITCODE -ne 0) { throw 'Compose configuration failed validation.' }
    if (-not $CheckOnly) {
        & docker.exe compose --env-file $envFile -f docker-compose.local-staging.yml up --build -d
        if ($LASTEXITCODE -ne 0) { throw 'Local staging failed to start. Inspect Compose logs.' }
        Write-Host 'Local staging: http://127.0.0.1:3100'
        Write-Host 'API: http://127.0.0.1:8100/ready'
    }
} finally { Pop-Location }
