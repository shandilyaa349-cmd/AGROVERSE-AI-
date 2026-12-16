# Local preview on unified development ports (8001/3001 by default). Run from PowerShell.
param(
    [switch]$BackendOnly,
    [int]$BackendPort = 8001,
    [int]$FrontendPort = 3001
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root 'backend'
$frontend = Join-Path $root 'frontend'
$logs = Join-Path $root 'tmp\preview'
New-Item -Path $logs -ItemType Directory -Force | Out-Null
$site = "http://127.0.0.1:$FrontendPort"
$api = "http://127.0.0.1:$BackendPort"

function Test-PreviewEndpoint([string]$Url) {
    try {
        $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 4 -MaximumRedirection 0
        if ($response.StatusCode -ne 200) { return $false }
        if ($Url -eq $site) { return $response.Content -match 'AGROVERSE AI' }
        return ($response.Content | ConvertFrom-Json).status -eq 'ready'
    } catch { return $false }
}

function Start-PreviewService($Name, $Directory, $Executable, $Arguments, $Url) {
    $process = Start-Process -FilePath $Executable -WorkingDirectory $Directory -ArgumentList $Arguments -PassThru -WindowStyle Hidden -RedirectStandardOutput "$logs\$Name.log" -RedirectStandardError "$logs\$Name.err.log"
    $deadline = (Get-Date).AddSeconds(90)
    do {
        if ($process.HasExited) { break }
        if (Test-PreviewEndpoint $Url) {
            Write-Host "$Name ready (PID $($process.Id))"
            return
        }
        Start-Sleep -Milliseconds 500
    } while ((Get-Date) -lt $deadline)
    throw "$Name failed to start. See $logs\$Name.err.log"
}

$settings = @{
    APP_ENV = 'development'
    FRONTEND_URL = $site
    CORS_ORIGINS = "$site,http://localhost:$FrontendPort"
    EMAIL_BACKEND = 'local_inbox'
    STORAGE_BACKEND = 'local'
    AI_PROVIDER = 'ollama'
    AGROVERSE_AI_PROVIDER = 'ollama'
    OLLAMA_BASE_URL = 'http://127.0.0.1:11434'
    OLLAMA_HOST = '127.0.0.1:11434'
    OLLAMA_MODEL = 'llama3.2:1b'
    ASK_SYNTHESIS_TIMEOUT_SECONDS = '90'
    MONITOR_SCHEDULER_ENABLED = 'false'
    TINYFISH_ENABLED = 'false'
    ASK_OPTIONAL_INTEGRATIONS_ENABLED = 'false'
    ASK_WORKER_POLL_SECONDS = '2'
    NEXT_PUBLIC_API_URL = '/api/v1'
    LOCAL_API_PROXY_TARGET = $api
    NEXT_PUBLIC_TURNSTILE_SITE_KEY = ''
}
if (-not $env:OLLAMA_MODELS -and (Test-Path 'D:\Ollama\Models\manifests\registry.ollama.ai\library\qwen2.5\1.5b')) {
    $settings.OLLAMA_MODELS = 'D:\Ollama\Models'
    $settings.OLLAMA_MODEL = 'qwen2.5:1.5b'
}
if (-not $env:DEMO_SEED_PASSWORD) { $settings.AGROVERSE_SKIP_DEMO_SEED = '1' }
$previous = @{}
try {
    foreach ($key in $settings.Keys) {
        $previous[$key] = [Environment]::GetEnvironmentVariable($key)
        [Environment]::SetEnvironmentVariable($key, $settings[$key])
    }
    try {
        $tags = "$env:OLLAMA_BASE_URL/api/tags"
        try {
            $models = Invoke-RestMethod $tags -TimeoutSec 3
        } catch {
            $ollama = (Get-Command ollama.exe -ErrorAction Stop).Source
            $server = Start-Process -FilePath $ollama -ArgumentList 'serve' -PassThru -WindowStyle Hidden -RedirectStandardOutput "$logs\ollama.log" -RedirectStandardError "$logs\ollama.err.log"
            $deadline = (Get-Date).AddSeconds(30)
            do {
                Start-Sleep -Milliseconds 500
                try { $models = Invoke-RestMethod $tags -TimeoutSec 3; break }
                catch { if ($server.HasExited -or (Get-Date) -ge $deadline) { throw } }
            } while ($true)
        }
        $chatModels = @($models.models.name | Where-Object { $_ -and $_ -notmatch 'embed|all-minilm' })
        if (-not $chatModels.Count) { throw 'No Ollama chat model installed.' }
        if ($env:OLLAMA_MODEL -notin $chatModels) { $env:OLLAMA_MODEL = $chatModels[0] }
        Write-Host "Ollama ready ($env:OLLAMA_MODEL)"
    } catch {
        Write-Warning "Ollama unavailable. Check ollama list and restart the preview. $($_.Exception.Message)"
    }
    & "$PSScriptRoot\start_local.ps1" -PrepareOnly
    if (-not (Test-PreviewEndpoint "$api/ready")) {
        Start-PreviewService 'api' $backend "$backend\.venv\Scripts\python.exe" "-m uvicorn app.main:app --host 127.0.0.1 --port $BackendPort --no-access-log" "$api/ready"
    }
    # Research jobs are queued independently of the optional monitor scheduler.
    $python = Join-Path $backend '.venv\Scripts\python.exe'
    $worker = Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object {
        $_.ExecutablePath -eq $python -and $_.CommandLine -match '\s-m\s+app\.ask_worker(\s|$)'
    }
    if (-not $worker) {
        $workerLog = Join-Path $logs 'ask.err.log'
        $child = Start-Process -FilePath $python -WorkingDirectory $backend -ArgumentList '-m app.ask_worker' -PassThru -WindowStyle Hidden -RedirectStandardOutput "$logs\ask.log" -RedirectStandardError $workerLog
        $deadline = (Get-Date).AddSeconds(60)
        while (-not (Select-String -LiteralPath $workerLog -Pattern 'ASK worker started' -Quiet -ErrorAction SilentlyContinue)) {
            if ($child.HasExited -or (Get-Date) -ge $deadline) { throw "ASK worker failed to start. See $workerLog" }
            Start-Sleep -Milliseconds 500
        }
        Write-Host "ASK worker ready (PID $($child.Id))"
    }
    if ($BackendOnly) { return }
    if (-not (Test-PreviewEndpoint $site)) {
        Push-Location $frontend
        try {
            & node.exe node_modules/next/dist/bin/next build
            if ($LASTEXITCODE -ne 0) { throw 'Local frontend build failed.' }
        } finally { Pop-Location }
        Start-PreviewService 'web' $frontend (Get-Command node.exe).Source "node_modules/next/dist/bin/next start --hostname 127.0.0.1 --port $FrontendPort" $site
    }
    Write-Host "Open $site"
} finally {
    foreach ($key in $previous.Keys) {
        [Environment]::SetEnvironmentVariable($key, $previous[$key])
    }
}
