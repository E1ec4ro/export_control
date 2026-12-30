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
$WeakPatterns = @("CHANGE_ME", "replace-with", "changeme", "password", "admin")
foreach ($Key in $RequiredSecrets) {
    if (-not $EnvMap.ContainsKey($Key) -or [string]::IsNullOrWhiteSpace($EnvMap[$Key])) {
        Write-Error "Missing required secret $Key in .env"
        exit 1
    }
    $Val = $EnvMap[$Key]
    if ($Val.Length -lt 16) {
        Write-Error "Secret $Key must be at least 16 characters long"
        exit 1
    }
    foreach ($Pat in $WeakPatterns) {
        if ($Val -imatch [regex]::Escape($Pat) -and $Key -ne "DATABASE_URL") {
            Write-Error "Secret $Key still uses placeholder or weak value matching '$Pat'"
            exit 1
        }
        if ($Key -eq "DATABASE_URL" -and $Val -imatch "CHANGE_ME") {
            Write-Error "DATABASE_URL still contains CHANGE_ME placeholder"
            exit 1
        }
    }
}

& (Join-Path $RepoRoot "scripts\init_tls.ps1")
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

Push-Location $RepoRoot
try {
    & docker compose -f docker-compose.yml -f docker-compose.windows.yml up -d --build
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }
} finally {
    Pop-Location
}
