<#
.SYNOPSIS
    Backup, restore, and isolated restore-verification script for AGROVERSE AI
    (PostgreSQL 16 + local object storage + configuration manifest).

.DESCRIPTION
    Supports three actions:
    - backup:   Dumps the PostgreSQL database (custom format .dump) and archives
                local object storage into a timestamped backup directory with
                SHA-256 checksums and a manifest JSON.
    - restore:  Restores a backup bundle into a target database and target object
                storage directory (use an isolated restore DB for rehearsals).
    - rehearse: Takes a fresh backup of the source database and object storage,
                creates/resets an isolated verification database, restores both
                DB and files into isolated targets, and compares table row counts,
                file counts, byte totals, and SHA-256 digests.

.EXAMPLE
    .\scripts\backup_restore.ps1 -Action rehearse -PgPort 5439 -SourceDb agroverse
#>

[CmdletBinding()]
param(
    [Parameter(Mandatory = $false)]
    [ValidateSet("backup", "restore", "rehearse")]
    [string]$Action = "rehearse",

    [string]$PgBinDir = "D:\pgsql16\bin",
    [string]$PgHost = "127.0.0.1",
    [int]$PgPort = 5439,
    [string]$PgUser = "agro_admin",
    [string]$PgPassword = "agroverse_admin_pass",

    [string]$SourceDb = "agroverse_db",
    [string]$RestoreDb = "agroverse_restore_verify",

    [string]$StorageDir = "d:\AGO AI\Aggro-AI\backend\storage_data",
    [string]$BackupRoot = "d:\AGO AI\.local-backups",
    [string]$BackupDir = "",
    [string]$RestoreStorageDir = "d:\AGO AI\.local-backups\restore_verify_storage"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Resolve-PgTool {
    param([string]$ToolName)
    $full = Join-Path $PgBinDir $ToolName
    if (-not (Test-Path $full)) {
        throw "PostgreSQL tool not found: $full"
    }
    return $full
}

function Invoke-Psql {
    param(
        [string]$Database,
        [string]$Sql
    )
    $psql = Resolve-PgTool "psql.exe"
    $prevPref = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $output = & $psql -h $PgHost -p $PgPort -U $PgUser -d $Database -v ON_ERROR_STOP=1 -t -A -c $Sql 2>&1
        $code = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $prevPref
    }
    if ($code -ne 0) {
        throw "psql failed ($Database): $($output | Out-String)"
    }
    $cleanLines = $output | Where-Object { $_ -notmatch "^NOTICE:" }
    return ($cleanLines | Out-String).Trim()
}

function Get-TableRowCounts {
    param([string]$Database)
    $sql = @"
SELECT table_schema || '.' || table_name AS tbl,
       (xpath('/row/cnt/text()', xml_count))[1]::text::int AS row_count
FROM (
    SELECT table_schema, table_name,
           query_to_xml(format('SELECT count(*) AS cnt FROM %I.%I', table_schema, table_name), false, true, '') AS xml_count
    FROM information_schema.tables
    WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
) sub
ORDER BY tbl;
"@
    $raw = Invoke-Psql -Database $Database -Sql $sql
    $counts = @{}
    if (-not [string]::IsNullOrWhiteSpace($raw)) {
        foreach ($line in ($raw -split "`r?`n")) {
            $trimmed = $line.Trim()
            if ($trimmed -match "^([^|]+)\|(\d+)$") {
                $counts[$Matches[1]] = [int]$Matches[2]
            }
        }
    }
    return $counts
}

function Get-StorageInventory {
    param([string]$Path)
    if (-not (Test-Path $Path)) {
        return @{
            exists = $false
            file_count = 0
            total_bytes = 0
            hashes = @{}
        }
    }
    $rootResolved = (Resolve-Path $Path).Path
    $files = @(Get-ChildItem -Path $Path -File -Recurse | Sort-Object FullName)
    $hashes = @{}
    [long]$totalBytes = 0
    foreach ($f in $files) {
        $rel = $f.FullName.Substring($rootResolved.Length).TrimStart('\', '/')
        $hash = (Get-FileHash -Path $f.FullName -Algorithm SHA256).Hash
        $hashes[$rel] = $hash
        $totalBytes += $f.Length
    }
    return @{
        exists = $true
        file_count = $files.Count
        total_bytes = $totalBytes
        hashes = $hashes
    }
}

function Invoke-Backup {
    param([string]$TargetBackupDir)

    New-Item -ItemType Directory -Path $TargetBackupDir -Force | Out-Null
    $pgDump = Resolve-PgTool "pg_dump.exe"
    $dumpFile = Join-Path $TargetBackupDir "postgres.dump"
    $storageArchive = Join-Path $TargetBackupDir "object_storage.zip"

    Write-Host "[backup] Dumping PostgreSQL '$SourceDb' (${PgHost}:${PgPort}) -> $dumpFile"
    & $pgDump -h $PgHost -p $PgPort -U $PgUser -F c -b -f $dumpFile $SourceDb
    if ($LASTEXITCODE -ne 0) {
        throw "pg_dump failed with exit code $LASTEXITCODE"
    }

    $storageInv = Get-StorageInventory -Path $StorageDir
    if (Test-Path $StorageDir) {
        $items = @(Get-ChildItem -Path $StorageDir -Force)
        if ($items.Count -gt 0) {
            Compress-Archive -Path (Join-Path $StorageDir "*") -DestinationPath $storageArchive -Force
        } else {
            Write-Host "[backup] Object storage '$StorageDir' has 0 files; skipping empty zip."
        }
    }

    $dbCounts = Get-TableRowCounts -Database $SourceDb
    $dumpHash = (Get-FileHash -Path $dumpFile -Algorithm SHA256).Hash
    $archiveHash = if (Test-Path $storageArchive) { (Get-FileHash -Path $storageArchive -Algorithm SHA256).Hash } else { $null }

    $manifest = [ordered]@{
        created_utc = (Get-Date).ToUniversalTime().ToString("o")
        pg_host = $PgHost
        pg_port = $PgPort
        source_db = $SourceDb
        dump_file = $dumpFile
        dump_sha256 = $dumpHash
        storage_dir = $StorageDir
        storage_archive = if (Test-Path $storageArchive) { $storageArchive } else { $null }
        storage_archive_sha256 = $archiveHash
        table_row_counts = $dbCounts
        storage_file_count = $storageInv.file_count
        storage_total_bytes = $storageInv.total_bytes
        storage_file_hashes = $storageInv.hashes
    }

    $manifestPath = Join-Path $TargetBackupDir "manifest.json"
    $manifest | ConvertTo-Json -Depth 6 | Set-Content -Path $manifestPath -Encoding UTF8
    Write-Host "[backup] Manifest written to $manifestPath"
    return $manifest
}

function Invoke-Restore {
    param(
        [string]$SourceBackupDir,
        [string]$TargetDb,
        [string]$TargetStorageDir
    )

    $dumpFile = Join-Path $SourceBackupDir "postgres.dump"
    $storageArchive = Join-Path $SourceBackupDir "object_storage.zip"
    if (-not (Test-Path $dumpFile)) {
        throw "Backup dump file not found: $dumpFile"
    }

    $pgRestore = Resolve-PgTool "pg_restore.exe"

    # Drop and recreate isolated target database cleanly
    Write-Host "[restore] Recreating target database '$TargetDb' on ${PgHost}:${PgPort}"
    $terminateSql = "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '$TargetDb' AND pid <> pg_backend_pid();"
    Invoke-Psql -Database "postgres" -Sql $terminateSql | Out-Null
    Invoke-Psql -Database "postgres" -Sql "DROP DATABASE IF EXISTS `"$TargetDb`";" | Out-Null
    Invoke-Psql -Database "postgres" -Sql "CREATE DATABASE `"$TargetDb`";" | Out-Null

    Write-Host "[restore] Restoring dump -> $TargetDb"
    $prevPref = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $restoreOut = & $pgRestore -h $PgHost -p $PgPort -U $PgUser -d $TargetDb --no-owner --no-privileges $dumpFile 2>&1
        $restoreCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $prevPref
    }
    if ($restoreCode -ne 0) {
        throw "pg_restore failed with exit code ${restoreCode}: $($restoreOut | Out-String)"
    }

    if (Test-Path $TargetStorageDir) {
        Remove-Item -Path $TargetStorageDir -Recurse -Force
    }
    New-Item -ItemType Directory -Path $TargetStorageDir -Force | Out-Null

    if (Test-Path $storageArchive) {
        Write-Host "[restore] Extracting object storage -> $TargetStorageDir"
        Expand-Archive -Path $storageArchive -DestinationPath $TargetStorageDir -Force
    } else {
        Write-Host "[restore] No object_storage.zip present (empty storage backup)."
    }
}

if (-not [string]::IsNullOrWhiteSpace($PgPassword)) {
    $env:PGPASSWORD = $PgPassword
}

$timestamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
if ([string]::IsNullOrWhiteSpace($BackupDir)) {
    $BackupDir = Join-Path $BackupRoot "backup_$timestamp"
}

switch ($Action) {
    "backup" {
        $manifest = Invoke-Backup -TargetBackupDir $BackupDir
        Write-Host "[done] Backup completed: $BackupDir"
    }
    "restore" {
        if (-not (Test-Path $BackupDir)) {
            throw "Specify an existing -BackupDir for restore."
        }
        Invoke-Restore -SourceBackupDir $BackupDir -TargetDb $RestoreDb -TargetStorageDir $RestoreStorageDir
        Write-Host "[done] Restore completed into DB '$RestoreDb' and '$RestoreStorageDir'"
    }
    "rehearse" {
        if ($RestoreDb -eq $SourceDb) {
            throw "Refusing to run rehearsal with RestoreDb equal to SourceDb ('$SourceDb')."
        }
        $manifest = Invoke-Backup -TargetBackupDir $BackupDir
        Invoke-Restore -SourceBackupDir $BackupDir -TargetDb $RestoreDb -TargetStorageDir $RestoreStorageDir

        $restoredCounts = Get-TableRowCounts -Database $RestoreDb
        $restoredStorage = Get-StorageInventory -Path $RestoreStorageDir

        $mismatches = @()
        foreach ($tbl in $manifest.table_row_counts.Keys) {
            $expected = $manifest.table_row_counts[$tbl]
            $actual = if ($restoredCounts.ContainsKey($tbl)) { $restoredCounts[$tbl] } else { -1 }
            if ($expected -ne $actual) {
                $mismatches += "Table ${tbl}: expected=$expected actual=$actual"
            }
        }
        if ($manifest.storage_file_count -ne $restoredStorage.file_count) {
            $mismatches += "Storage file count: expected=$($manifest.storage_file_count) actual=$($restoredStorage.file_count)"
        }
        foreach ($rel in $manifest.storage_file_hashes.Keys) {
            $expectedHash = $manifest.storage_file_hashes[$rel]
            $actualHash = $restoredStorage.hashes[$rel]
            if ($expectedHash -ne $actualHash) {
                $mismatches += "Storage hash mismatch for $rel"
            }
        }

        $report = [ordered]@{
            rehearsal_utc = (Get-Date).ToUniversalTime().ToString("o")
            backup_dir = $BackupDir
            source_db = $SourceDb
            restore_db = $RestoreDb
            restore_storage_dir = $RestoreStorageDir
            source_table_counts = $manifest.table_row_counts
            restored_table_counts = $restoredCounts
            source_storage_files = $manifest.storage_file_count
            restored_storage_files = $restoredStorage.file_count
            source_storage_bytes = $manifest.storage_total_bytes
            restored_storage_bytes = $restoredStorage.total_bytes
            mismatches = $mismatches
            status = if (@($mismatches).Count -eq 0) { "PASS" } else { "FAIL" }
        }
        $reportPath = Join-Path $BackupDir "rehearsal_verification.json"
        $report | ConvertTo-Json -Depth 6 | Set-Content -Path $reportPath -Encoding UTF8
        Write-Host "[rehearse] Verification report written to $reportPath"
        $report | ConvertTo-Json -Depth 4 | Write-Host
        if (@($mismatches).Count -gt 0) {
            throw "Backup/restore rehearsal detected mismatches: $($mismatches -join '; ')"
        }
        Write-Host "[done] Isolated backup/restore rehearsal PASSED."
    }
}
