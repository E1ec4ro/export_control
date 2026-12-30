param(
    [string]$BackupDir = "",
    [int]$RetentionDays = 30,
    [int]$BackupKeepDays = 14
)

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$EnvFile = Join-Path $RepoRoot ".env"
if (-not (Test-Path $EnvFile)) {
    Write-Error "Missing .env file in $RepoRoot."
    exit 1
}

$EnvMap = @{}
foreach ($Line in Get-Content $EnvFile -Encoding UTF8) {
    $Trimmed = $Line.Trim()
    if (-not $Trimmed -or $Trimmed.StartsWith("#")) {
        continue
    }
    $Idx = $Trimmed.IndexOf("=")
    if ($Idx -gt 0) {
        $EnvMap[$Trimmed.Substring(0, $Idx).Trim()] = $Trimmed.Substring($Idx + 1).Trim().Trim('"').Trim("'")
    }
}

$PgUser = if ($EnvMap.ContainsKey("POSTGRES_USER") -and $EnvMap["POSTGRES_USER"]) { $EnvMap["POSTGRES_USER"] } else { "ec_user" }
$PgDb = if ($EnvMap.ContainsKey("POSTGRES_DB") -and $EnvMap["POSTGRES_DB"]) { $EnvMap["POSTGRES_DB"] } else { "export_control" }

if ([string]::IsNullOrWhiteSpace($BackupDir)) {
    $BackupDir = Join-Path $RepoRoot "backups"
}
if (-not (Test-Path $BackupDir)) {
    New-Item -ItemType Directory -Path $BackupDir -Force | Out-Null
}

$Stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$SqlPath = Join-Path $BackupDir "ec_postgres_$Stamp.sql"
$GzPath = "$SqlPath.gz"
$UploadsTar = Join-Path $BackupDir "ec_uploads_$Stamp.tar.gz"

Push-Location $RepoRoot
try {
    & docker compose -f docker-compose.yml -f docker-compose.windows.yml exec -T ec-postgres pg_dump -U $PgUser -d $PgDb --clean --if-exists > $SqlPath
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }
    & python -c "import gzip, pathlib, shutil, sys; src, dst = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]); f_in = src.open('rb'); f_out = gzip.open(dst, 'wb'); shutil.copyfileobj(f_in, f_out); f_in.close(); f_out.close(); src.unlink()" $SqlPath $GzPath
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }

    & docker compose -f docker-compose.yml -f docker-compose.windows.yml exec -T ec-web tar -czf /tmp/ec_uploads_bkp.tar.gz -C /var/lib/ec/uploads .
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }
    & docker cp ec-web:/tmp/ec_uploads_bkp.tar.gz $UploadsTar
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }
    & docker compose -f docker-compose.yml -f docker-compose.windows.yml exec -T ec-web rm -f /tmp/ec_uploads_bkp.tar.gz

    $PruneSql = "DELETE FROM analysis_job WHERE status IN ('completed', 'failed') AND updated_at < NOW() - INTERVAL '$RetentionDays days';"
    & docker compose -f docker-compose.yml -f docker-compose.windows.yml exec -T ec-postgres psql -U $PgUser -d $PgDb -c $PruneSql
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }
} finally {
    Pop-Location
}

$Cutoff = (Get-Date).AddDays(-$BackupKeepDays)
Get-ChildItem -Path $BackupDir -File | Where-Object { $_.LastWriteTime -lt $Cutoff } | Remove-Item -Force

Write-Output "Backup complete: $GzPath and $UploadsTar"

