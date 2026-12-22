$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$dir = Join-Path $root "tmp\phase3-llama-b13595"
$zip = Join-Path $dir "runtime.zip"
$bin = Join-Path $dir "bin"
$url = "https://github.com/ggml-org/llama.cpp/releases/download/b13595/llama-b13595-bin-win-cpu-x64.zip"
$sha = "0694c67b00dde53f8db856474cae4b45ae7619bb25dbec16a10dabc540c98a7f"
New-Item -ItemType Directory -Force $dir | Out-Null
if (!(Test-Path $zip)) {
    Invoke-WebRequest -Uri $url -OutFile $zip
}
if ((Get-FileHash $zip -Algorithm SHA256).Hash.ToLowerInvariant() -ne $sha) {
    throw "Runtime archive digest mismatch. Remove the invalid archive before retrying."
}
if (!(Test-Path $bin)) {
    Expand-Archive -LiteralPath $zip -DestinationPath $bin
}
$server = Join-Path $bin "llama-server.exe"
if (!(Test-Path $server) -or (Get-FileHash $server -Algorithm SHA256).Hash.ToLowerInvariant() -ne
    "b1f75620d147c83e6523dc904310403652cb2d89e5f55184df708049f1b34b82") {
    throw "Extracted server is missing or differs from the pinned release."
}
Write-Host "Pinned CPU runtime ready at $server"
Write-Host "The GGUF must be present at artifacts\agri-qwen-grounded-v3-f16.gguf."
