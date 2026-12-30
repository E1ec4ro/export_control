param(
    [string]$SqlitePath = $env:LEGACY_SQLITE_PATH
)

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$EnvFile = Join-Path $RepoRoot ".env"

if (-not (Test-Path $EnvFile)) {
    Write-Error "Missing .env file in $RepoRoot. Copy .env.example to .env and set strong secrets."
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
        $K = $Trimmed.Substring(0, $Idx).Trim()
        $V = $Trimmed.Substring($Idx + 1).Trim().Trim('"').Trim("'")
        $EnvMap[$K] = $V
    }
}

$RequiredSecrets = @("POSTGRES_PASSWORD", "DATABASE_URL", "SECRET_KEY", "ADMIN_PASSWORD", "EC_CORE_API_TOKEN", "EC_DOCS_API_TOKEN")
foreach ($Key in $RequiredSecrets) {
    if (-not $EnvMap.ContainsKey($Key) -or $EnvMap[$Key].Length -lt 16 -or $EnvMap[$Key] -imatch "CHANGE_ME") {
        Write-Error "Invalid or placeholder secret $Key in .env"
        exit 1
    }
}

Push-Location $RepoRoot
try {
    & docker compose -f docker-compose.yml -f docker-compose.windows.yml up -d --wait ec-postgres
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }

    & docker compose -f docker-compose.yml -f docker-compose.windows.yml up ec-log-init
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }

    & docker compose -f docker-compose.yml -f docker-compose.windows.yml run --rm --no-deps ec-web python -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }

    if (-not [string]::IsNullOrWhiteSpace($SqlitePath)) {
        $ResolvedSqlite = (Resolve-Path $SqlitePath).Path
        if (-not (Test-Path $ResolvedSqlite)) {
            Write-Error "SQLite file not found: $SqlitePath"
            exit 1
        }
        $MountArg = "${ResolvedSqlite}:/tmp/users.db:ro"
        $MigArgs = @(
            "compose", "-f", "docker-compose.yml", "-f", "docker-compose.windows.yml",
            "run", "--rm", "--no-deps", "-v", $MountArg,
            "ec-web", "python", "-m", "scripts.migrate_sqlite_to_postgres",
            "--sqlite", "/tmp/users.db",
            "--pg-url", $EnvMap["DATABASE_URL"],
            "--storage-dir", "/var/lib/ec/uploads"
        )
        $AdminEmails = if ($env:ADMIN_EMAILS) { $env:ADMIN_EMAILS } elseif ($EnvMap.ContainsKey("ADMIN_EMAILS")) { $EnvMap["ADMIN_EMAILS"] } else { "" }
        if (-not [string]::IsNullOrWhiteSpace($AdminEmails)) {
            $MigArgs += @("--admin-emails", $AdminEmails)
        }
        & docker @MigArgs
        if ($LASTEXITCODE -ne 0) {
            exit $LASTEXITCODE
        }
    }
} finally {
    Pop-Location
}
