param(
    [string]$PgBin = "D:\pgsql16\bin",
    [string]$PgData = "D:\AGO AI\.local-pgdata",
    [int]$PgPort = 5439,
    [string]$BackendHost = "127.0.0.1",
    [int]$BackendPort = 8001,
    [int]$FrontendPort = 3001,
    [switch]$PrepareOnly,
    [switch]$ApiOnly,
    [switch]$SkipWorker
)

$ErrorActionPreference = "Stop"
if ($SkipWorker -or $BackendHost -ne '127.0.0.1') { $ApiOnly = $true }

# The normal entry point starts the complete local workspace. Preparation and
# API-only modes remain available to existing scripts.
if (-not $PrepareOnly -and -not $ApiOnly) {
    & (Join-Path $PSScriptRoot 'start_preview.ps1') -BackendPort $BackendPort -FrontendPort $FrontendPort `
        -PgBin $PgBin -PgData $PgData -PgPort $PgPort
    return
}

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
    $logDir = Join-Path $PSScriptRoot "..\tmp"
    New-Item -ItemType Directory -Force -Path $logDir | Out-Null
    $logFile = Join-Path $logDir "postgres-startup.log"
    & $pgCtl -D $PgData -l $logFile -o "-h 127.0.0.1 -p $PgPort" -w -t 180 start
    if ($LASTEXITCODE -ne 0) {
        throw "PostgreSQL failed to start. Inspect '$logFile'."
    }
}

$deadline = (Get-Date).AddSeconds(180)
do {
    & $pgIsReady -h 127.0.0.1 -p $PgPort -U agro_admin -d postgres *> $null
    if ($LASTEXITCODE -eq 0) { break }
    Start-Sleep -Milliseconds 500
} while ((Get-Date) -lt $deadline)

if ($LASTEXITCODE -ne 0) {
    throw "PostgreSQL did not become ready on port $PgPort within 180 seconds."
}

Push-Location (Join-Path $PSScriptRoot "..\backend")
$workerProcess = $null
try {
    # Use the development defaults when .env is absent. Never migrate a remote DB here.
    & ".\.venv\Scripts\python.exe" -c "from app.core.config import get_settings; from sqlalchemy.engine import make_url; s=get_settings(); urls=[make_url(x) for x in (s.DATABASE_URL,s.DATABASE_ADMIN_URL) if x]; raise SystemExit(0 if urls and all(u.host in ('127.0.0.1','localhost') and u.port == $PgPort for u in urls) else 1)"
    if ($LASTEXITCODE -ne 0) { throw "Check the local database configuration for port $PgPort." }
    & ".\.venv\Scripts\python.exe" ..\scripts\setup_local_vault.py $PgPort
    if ($LASTEXITCODE -ne 0) { throw 'Local vault setup failed. Check backend/.env permissions.' }
    & ".\.venv\Scripts\alembic.exe" upgrade head
    if ($LASTEXITCODE -ne 0) { throw "Alembic migrations failed." }
    if ($PrepareOnly) { return }

    if (-not $SkipWorker) {
        $pythonExe = (Resolve-Path ".\.venv\Scripts\python.exe").Path
        $existingWorker = Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue | Where-Object {
            $_.ExecutablePath -eq $pythonExe -and $_.CommandLine -match '\s-m\s+app\.ask_worker(\s|$)'
        }
        if (-not $existingWorker) {
            $workerLogDir = Join-Path $PSScriptRoot "..\tmp"
            New-Item -ItemType Directory -Force -Path $workerLogDir | Out-Null
            $workerProcess = Start-Process -FilePath $pythonExe -WorkingDirectory (Get-Location).Path -ArgumentList "-m app.ask_worker" -PassThru -WindowStyle Hidden -RedirectStandardOutput (Join-Path $workerLogDir "ask-worker.log") -RedirectStandardError (Join-Path $workerLogDir "ask-worker.err.log")
            Write-Host "Started ASK worker (PID $($workerProcess.Id))"
        }
    }

    & ".\.venv\Scripts\uvicorn.exe" app.main:app --host $BackendHost --port $BackendPort
} finally {
    if ($workerProcess -and -not $workerProcess.HasExited) {
        Stop-Process -Id $workerProcess.Id -ErrorAction SilentlyContinue
    }
    Pop-Location
}
