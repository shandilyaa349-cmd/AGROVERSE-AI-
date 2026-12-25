param([string]$PostgresBin = 'D:\pgsql16\bin', [switch]$RealEmbeddings)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$backend = Join-Path $root 'backend'
$python = Join-Path $backend '.venv\Scripts\python.exe'
$work = Join-Path $root ('tmp\phase5-rag-' + [guid]::NewGuid().ToString('N'))
$data = Join-Path $work 'data'
$null = New-Item -ItemType Directory -Path $work -Force
if ($RealEmbeddings) {
    $python = Join-Path $root 'tmp\phase4-venv\Scripts\python.exe'
    $model = Join-Path $root 'tmp\phase4-model-ready'
    if (!(Test-Path $python) -or !(Test-Path (Join-Path $model 'model.safetensors'))) {
        throw 'The local Phase 4 embedding environment and model are required.'
    }
    $manifest = Join-Path $work 'embedding-manifest.json'
    $manifestJson = @{ backend = 'sentence_transformers'; model_path = $model
       artifact_sha256 = '2578089e2307ea9489d5424306c619612fee80b37c0098359780c1ab794ab0c9' } | ConvertTo-Json
    [System.IO.File]::WriteAllText($manifest, $manifestJson, [System.Text.UTF8Encoding]::new($false))
    $env:AGROVERSE_NATIVE_EMBEDDING_MANIFEST = $manifest
    $env:PHASE5_REAL_EMBEDDINGS = '1'
    $env:HF_HUB_OFFLINE = '1'
    $env:TRANSFORMERS_OFFLINE = '1'
    $env:HF_HUB_DISABLE_TELEMETRY = '1'
    $env:OMP_NUM_THREADS = '2'
    $env:MKL_NUM_THREADS = '2'
} else {
    $env:PHASE5_REAL_EMBEDDINGS = '0'
}
$listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, 0)
$listener.Start()
$port = $listener.LocalEndpoint.Port
$listener.Stop()
if ($port -in @(5432, 5439, 11434, 15432)) { throw 'Reserved service port selected.' }
$database = 'phase5_rag_' + [guid]::NewGuid().ToString('N')
function Invoke-Phase5Command([string]$File, [string[]]$Arguments) {
    & $File @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Command failed with exit code $LASTEXITCODE." }
}
$started = $false
try {
    Invoke-Phase5Command "$PostgresBin\initdb.exe" @('-D', $data, '-U', 'phase5_admin', '-A', 'trust', '-E', 'UTF8', '--no-locale', '--no-sync') | Out-Null
    $options = "-h 127.0.0.1 -p $port -c fsync=off -c synchronous_commit=off"
    $startArgs = "-D `"$data`" -l `"$work\postgres.log`" -o `"$options`" -w start"
    $process = Start-Process -FilePath "$PostgresBin\pg_ctl.exe" -ArgumentList $startArgs -PassThru -WindowStyle Hidden `
        -RedirectStandardOutput "$work\start.out" -RedirectStandardError "$work\start.err"
    $process.WaitForExit()
    # Windows PowerShell can lose the exit code of a redirected Start-Process.
    & "$PostgresBin\pg_ctl.exe" -D $data status | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Disposable PostgreSQL startup failed.' }
    $started = $true
    $connection = @('-h', '127.0.0.1', '-p', "$port", '-U', 'phase5_admin')
    Invoke-Phase5Command "$PostgresBin\createdb.exe" ($connection + @($database))
    Invoke-Phase5Command "$PostgresBin\psql.exe" ($connection + @('-d', $database, '-v', 'ON_ERROR_STOP=1', '-c',
        'CREATE ROLE phase5_runtime LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS')) | Out-Null
    $env:APP_ENV = 'test'
    $env:DATABASE_URL = "postgresql+pg8000://phase5_runtime@127.0.0.1:$port/$database"
    $env:DATABASE_ADMIN_URL = "postgresql+pg8000://phase5_admin@127.0.0.1:$port/$database"
    $env:PHASE5_RAG_DISPOSABLE = '1'
    $env:ASK_EMBEDDING_PROVIDER = 'disabled'
    $env:ASK_ALLOW_PAID_PROVIDERS = 'false'
    $env:AGROVERSE_DISABLE_OLLAMA = '1'
    $env:STAGING_OFFLINE_PROVIDERS = 'true'
    Push-Location $backend
    try {
        Invoke-Phase5Command $python @('-m', 'alembic', 'upgrade', 'head')
        Invoke-Phase5Command "$PostgresBin\psql.exe" ($connection + @('-d', $database, '-v', 'ON_ERROR_STOP=1', '-c',
            'GRANT USAGE ON SCHEMA public TO phase5_runtime; GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO phase5_runtime; GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO phase5_runtime;')) | Out-Null
        $previousPath = $env:PYTHONPATH
        try {
            $env:PYTHONPATH = "$PSScriptRoot;$backend"
            $pytestArgs = @('-m', 'pytest', '-q', '-p', 'phase3_network_guard')
            if ($RealEmbeddings) {
                $pytestArgs += 'tests/test_phase5_rag_pgvector.py::test_pg_http_real_local_embeddings'
            } else {
                $pytestArgs += @(
                    'tests/test_phase5_rag_pgvector.py::test_pg_rls_denies_unscoped_and_cross_tenant_access'
                    'tests/test_phase5_rag_pgvector.py::test_pg_http_reindex_and_vector_retrieval'
                    'tests/test_phase5_rag_pgvector.py::test_pg_http_denial_and_failure_are_atomic'
                    'tests/test_phase5_rag_pgvector.py::test_pg_keyword_fallback_preserves_hindi'
                    'tests/test_phase5_rag_pgvector.py::test_pg_http_private_intelligence_owner_and_provider_guard'
                )
            }
            Invoke-Phase5Command $python $pytestArgs
        } finally { $env:PYTHONPATH = $previousPath }
    } finally { Pop-Location }
} finally {
    if ($started -or (Test-Path (Join-Path $data 'postmaster.pid'))) {
        Invoke-Phase5Command "$PostgresBin\pg_ctl.exe" @('-D', $data, '-m', 'fast', '-w', 'stop') | Out-Null
    }
    Write-Host "Disposable cluster stopped. Test files retained at $work"
}
