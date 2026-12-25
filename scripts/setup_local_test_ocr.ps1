$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$work = Join-Path $root 'tmp\ocr-tools'
$target = Join-Path $work 'tesseract'
if (Test-Path (Join-Path $target 'tesseract.exe')) {
    Write-Host "Local Tesseract is ready at $target"
    return
}
New-Item -ItemType Directory -Path $work -Force | Out-Null
& npm pack '7zip-bin-full@26.6.0' --ignore-scripts --pack-destination $work --silent
if ($LASTEXITCODE -ne 0) { throw 'Could not obtain the pinned archive utility.' }
& tar -xzf (Join-Path $work '7zip-bin-full-26.6.0.tgz') -C $work
if ($LASTEXITCODE -ne 0) { throw 'Could not unpack the archive utility.' }
$installer = Join-Path $work 'tesseract-setup.exe'
Invoke-WebRequest -Uri 'https://github.com/UB-Mannheim/tesseract/releases/download/v5.4.0.20240606/tesseract-ocr-w64-setup-5.4.0.20240606.exe' -OutFile $installer
if ((Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash -ne 'C885FFF6998E0608BA4BB8AB51436E1C6775C2BAFC2559A19B423E18678B60C9') {
    throw 'Tesseract installer checksum mismatch.'
}
New-Item -ItemType Directory -Path $target -Force | Out-Null
$archiver = Join-Path $work 'package\win\x64\7z.exe'
& $archiver x $installer "-o$target" -y | Out-Null
if ($LASTEXITCODE -gt 1 -or !(Test-Path (Join-Path $target 'tesseract.exe')) -or
    !(Test-Path (Join-Path $target 'tessdata\eng.traineddata'))) {
    throw 'Tesseract extraction failed.'
}
Write-Host "Local Tesseract is ready at $target"
