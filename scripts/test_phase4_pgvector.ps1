param(
    [string]$PostgresBin = 'D:\pgsql16\bin',
    [string]$Python = '.\tmp\phase4-venv\Scripts\python.exe',
    [string]$Model = '.\tmp\phase4-model-ready',
    [string]$Sha256 = '2578089e2307ea9489d5424306c619612fee80b37c0098359780c1ab794ab0c9'
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$modelPath = (Resolve-Path $Model).Path
$pythonPath = (Resolve-Path $Python).Path
$port = 15432
# Never connect to an existing listener on this port.
$listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $port)
try { $listener.Start() } finally { $listener.Stop() }
$work = Join-Path $root ('tmp\phase4-pgvector-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work | Out-Null
$data = Join-Path $work 'data'
$manifest = Join-Path $work 'manifest.json'
$json = @{ backend = 'sentence_transformers'; model_path = $modelPath; artifact_sha256 = $Sha256 } | ConvertTo-Json
[System.IO.File]::WriteAllText($manifest, $json, [System.Text.UTF8Encoding]::new($false))
function Invoke-CheckedCommand([string]$File, [string[]]$Arguments) {
    & $File @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Command failed with exit code $LASTEXITCODE." }
}
$started = $false
try {
    Invoke-CheckedCommand "$PostgresBin\initdb.exe" @('-D', $data, '-U', 'phase4_admin', '-A', 'trust', '-E', 'UTF8', '--no-locale', '--no-sync') | Out-Null
    $arguments = "-D `"$data`" -l `"$work\postgres.log`" -o `"-h 127.0.0.1 -p $port -c fsync=off -c synchronous_commit=off`" -w start"
    $process = Start-Process "$PostgresBin\pg_ctl.exe" -ArgumentList $arguments -PassThru -WindowStyle Hidden `
        -RedirectStandardOutput "$work\start.out" -RedirectStandardError "$work\start.err"
    $process.WaitForExit()
    # Windows PowerShell can lose ExitCode for redirected Start-Process calls.
    & "$PostgresBin\pg_ctl.exe" -D $data status | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Disposable PostgreSQL startup failed." }
    Invoke-CheckedCommand "$PostgresBin\pg_isready.exe" @("-h", "127.0.0.1", "-p", "$port", "-U", "phase4_admin", "-d", "postgres")
    $started = $true
    Invoke-CheckedCommand "$PostgresBin\createdb.exe" @('-h', '127.0.0.1', '-p', "$port", '-U', 'phase4_admin', 'phase4_embeddings_test')
    Invoke-CheckedCommand "$PostgresBin\psql.exe" @('-h', '127.0.0.1', '-p', "$port", '-U', 'phase4_admin', '-d', 'phase4_embeddings_test', '-v', 'ON_ERROR_STOP=1', '-c', 'CREATE EXTENSION vector')
    $env:PHASE4_DISPOSABLE_PGVECTOR_URL = "postgresql+pg8000://phase4_admin@127.0.0.1:$port/phase4_embeddings_test"
    $env:AGROVERSE_NATIVE_EMBEDDING_MANIFEST = $manifest
    $env:AGROVERSE_DISABLE_OLLAMA = '1'
    $env:HF_HUB_OFFLINE = '1'; $env:TRANSFORMERS_OFFLINE = '1'; $env:HF_HUB_DISABLE_TELEMETRY = '1'
    $env:OMP_NUM_THREADS = '2'; $env:MKL_NUM_THREADS = '2'; $env:OPENBLAS_NUM_THREADS = '2'
    $env:PYTHONPATH = "$root\scripts;$root\backend"
    Push-Location $root
    try { Invoke-CheckedCommand $pythonPath @('-m', 'pytest', '-q', '-p', 'phase3_network_guard', 'backend/tests/test_phase4_pgvector_local.py') }
    finally { Pop-Location }
} finally {
    if ($started -or (Test-Path (Join-Path $data 'postmaster.pid'))) { Invoke-CheckedCommand "$PostgresBin\pg_ctl.exe" @('-D', $data, '-m', 'fast', '-t', '120', '-w', 'stop') }
    Write-Host "Disposable test files retained at $work"
}
