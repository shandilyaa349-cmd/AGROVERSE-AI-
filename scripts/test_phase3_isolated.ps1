param(
    [string]$PostgresBin = "D:\pgsql16\bin",
    [switch]$Native,
    [switch]$Full,
    [switch]$Phase4
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$data = Join-Path $root ("tmp\phase3-pg-" + [guid]::NewGuid().ToString("N"))
$log = "$data.log"
$listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, 0)
$listener.Start()
$port = $listener.LocalEndpoint.Port
$listener.Stop()
if ($port -eq 5439) { throw "Refusing the application database port." }
function Invoke-CheckedCommand([string]$File, [string[]]$Arguments) {
    & $File @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Command failed with exit code $LASTEXITCODE." }
}
$started = $false
try {
    $initArgs = @("-D", $data, "-U", "phase3_admin", "-A", "trust", "-E", "UTF8", "--no-locale")
    $initArgs += "--no-sync"
    Invoke-CheckedCommand "$PostgresBin\initdb.exe" $initArgs | Out-Null
    # Redirect the detached server's inherited handles to files on Windows.
    # These fresh, disposable clusters contain synthetic data only.
    $pgOptions = "-h 127.0.0.1 -p $port -c fsync=off -c synchronous_commit=off"
    $startArgs = "-D `"$data`" -l `"$log`" -o `"$pgOptions`" -w start"
    $start = Start-Process -FilePath "$PostgresBin\pg_ctl.exe" -ArgumentList $startArgs -PassThru -WindowStyle Hidden `
        -RedirectStandardOutput "$log.start.out" -RedirectStandardError "$log.start.err"
    $start.WaitForExit()
    # Windows PowerShell can lose ExitCode for redirected Start-Process calls.
    & "$PostgresBin\pg_ctl.exe" -D $data status | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Disposable PostgreSQL startup failed." }
    Invoke-CheckedCommand "$PostgresBin\pg_isready.exe" @("-h", "127.0.0.1", "-p", "$port", "-U", "phase3_admin", "-d", "postgres")
    $started = $true
    Invoke-CheckedCommand "$PostgresBin\psql.exe" @("-h", "127.0.0.1", "-p", "$port", "-U", "phase3_admin", "-d", "postgres", "-c", "CREATE ROLE phase3_runtime LOGIN NOSUPERUSER NOBYPASSRLS") | Out-Null
    Invoke-CheckedCommand "$PostgresBin\createdb.exe" @("-h", "127.0.0.1", "-p", "$port", "-U", "phase3_admin", "phase3_test") | Out-Null
    $env:APP_ENV = "test"
    $env:DATABASE_URL = "postgresql+pg8000://phase3_runtime@127.0.0.1:$port/phase3_test"
    $env:DATABASE_ADMIN_URL = "postgresql+pg8000://phase3_admin@127.0.0.1:$port/phase3_test"
    # Recovery tests use a disk-only inbox. External delivery remains disabled.
    $env:EMAIL_BACKEND = "local_inbox"
    $env:LOCAL_EMAIL_INBOX_PATH = Join-Path $data "synthetic-inbox"
    $env:OUTREACH_DELIVERY_ENABLED = "false"
    $env:ASK_ALLOW_PAID_PROVIDERS = "false"
    $env:TINYFISH_ENABLED = "false"
    $env:ASK_PUBLIC_WEB_ENABLED = "false"
    $env:MONITOR_SCHEDULER_ENABLED = "false"
    $env:ASK_EMBEDDING_PROVIDER = "disabled"
    # Full-suite tests use mocked Ollama adapters. The network guard still
    # blocks the real service port and external connections.
    $env:AGROVERSE_DISABLE_OLLAMA = if ($Full) { "0" } else { "1" }
    $env:AGROVERSE_PHASE3_ISOLATED = if ($Native -or $Phase4) { "1" } else { "0" }
    $env:AGROVERSE_NATIVE_ENABLED = if ($Native -or $Phase4) { "1" } else { "0" }
    if ($Phase4) { $env:AGROVERSE_NATIVE_STARTUP_TIMEOUT_SECONDS = "600" }
    Push-Location (Join-Path $root "backend")
    try {
        Invoke-CheckedCommand ".\.venv\Scripts\python.exe" @("-m", "alembic", "upgrade", "head")
        Invoke-CheckedCommand "$PostgresBin\psql.exe" @("-h", "127.0.0.1", "-p", "$port", "-U", "phase3_admin", "-d", "phase3_test", "-c",
            "GRANT USAGE ON SCHEMA public TO phase3_runtime; GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO phase3_runtime; GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO phase3_runtime; GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO phase3_runtime;")
        $tests = @("tests/test_native_math.py", "tests/test_native_grounding.py", "tests/test_native_router.py",
                   "tests/test_native_embeddings.py", "tests/test_native_core.py", "tests/test_native_core_live.py",
                   "tests/test_phase4_native_workflows.py",
                   "tests/test_ask_api.py::test_rename_conversation_is_private_and_validated",
                   "tests/test_ask_dispatch_and_edge_limits.py::test_database_rate_limit_is_shared_across_instances",
                   "tests/test_ask_embeddings.py", "tests/test_ask_quality.py")
        $previousPythonPath = $env:PYTHONPATH
        try {
            $env:PYTHONPATH = "$PSScriptRoot;$previousPythonPath"
            if ($Phase4) {
                Invoke-CheckedCommand ".\.venv\Scripts\python.exe" @("-m", "pytest", "-q", "-s", "-o", "faulthandler_timeout=60", "-p", "phase3_network_guard", "tests/test_phase4_native_workflows.py")
            } elseif ($Full) {
                Invoke-CheckedCommand ".\.venv\Scripts\python.exe" @("-m", "pytest", "-v", "--tb=short", "-o", "faulthandler_timeout=60", "-p", "phase3_network_guard", "-m", "not integration")
            } else {
                Invoke-CheckedCommand ".\.venv\Scripts\python.exe" (@("-m", "pytest", "-q", "-p", "phase3_network_guard") + $tests)
            }
        } finally { $env:PYTHONPATH = $previousPythonPath }
    } finally { Pop-Location }
} finally {
    if ($started -or (Test-Path (Join-Path $data 'postmaster.pid'))) { & "$PostgresBin\pg_ctl.exe" -D $data -m fast -w stop | Out-Null }
    Write-Host "Disposable test cluster retained at $data"
}
