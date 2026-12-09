param(
    [string]$PgBin = "D:\pgsql16\bin",
    [string]$PgData = "D:\AGO AI\.local-pgdata",
    [int]$PgPort = 5439,
    [string]$BackendHost = "127.0.0.1",
    [int]$BackendPort = 8001
)

$ErrorActionPreference = "Stop"

$pgCtl = Join-Path $PgBin "pg_ctl.exe"
$pgIsReady = Join-Path $PgBin "pg_isready.exe"
if (-not (Test-Path -LiteralPath $pgCtl) -or -not (Test-Path -LiteralPath $pgIsReady)) {
    throw "PostgreSQL tools not found in '$PgBin'. Pass -PgBin with the PostgreSQL bin directory."
}
if (-not (Test-Path -LiteralPath $PgData)) {
    throw "PostgreSQL data directory not found at '$PgData'. Initialize it before starting the app."
}

& $pgCtl -D $PgData status *> $null
if ($LASTEXITCODE -ne 0) {
    $logFile = Join-Path $PgData "postgres-startup.log"
    & $pgCtl -D $PgData -l $logFile start
    if ($LASTEXITCODE -ne 0) {
        throw "PostgreSQL failed to start. Inspect '$logFile'."
    }
}

$deadline = (Get-Date).AddSeconds(30)
do {
    & $pgIsReady -h 127.0.0.1 -p $PgPort -U agro_admin -d postgres *> $null
    if ($LASTEXITCODE -eq 0) { break }
    Start-Sleep -Milliseconds 500
} while ((Get-Date) -lt $deadline)

if ($LASTEXITCODE -ne 0) {
    throw "PostgreSQL did not become ready on port $PgPort within 30 seconds."
}

Push-Location (Join-Path $PSScriptRoot "..\backend")
try {
    if (-not (Test-Path -LiteralPath ".env")) {
        Copy-Item "..\.env.local.example" ".env"
    }
    & ".\.venv\Scripts\alembic.exe" upgrade head
    if ($LASTEXITCODE -ne 0) { throw "Alembic migrations failed." }
    & ".\.venv\Scripts\uvicorn.exe" app.main:app --host $BackendHost --port $BackendPort
} finally {
    Pop-Location
}
