param(
    [string]$PolicyVersion = "1.0.0",
    [switch]$IncludeDb
)

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$PolicyRepo = (Resolve-Path (Join-Path $RepoRoot "..\ec-policy-data")).Path
$OutDir = Join-Path $RepoRoot "policy_pack"
$PrivKey = Join-Path $OutDir "private.pem"
$PubKey = Join-Path $OutDir "public.pem"
$PackPath = Join-Path $OutDir "policy.pack"

if (-not (Test-Path $OutDir)) {
    New-Item -ItemType Directory -Path $OutDir -Force | Out-Null
}

if (-not (Test-Path $PrivKey) -or -not (Test-Path $PubKey)) {
    & python -c "import pathlib, sys; sys.path.insert(0, sys.argv[1]); from ec_policy.signer import generate_keypair; priv, pub = generate_keypair(); pathlib.Path(sys.argv[2]).write_bytes(priv); pathlib.Path(sys.argv[3]).write_bytes(pub)" $PolicyRepo $PrivKey $PubKey
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }
}

$BuildArgs = @(
    (Join-Path $PolicyRepo "scripts\build_policy_pack.py"),
    "--root", $PolicyRepo,
    "--output", $PackPath,
    "--policy-version", $PolicyVersion,
    "--private-key", $PrivKey
)
if ($IncludeDb) {
    $BuildArgs += "--include-db"
}

& python @BuildArgs
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

& python -c "import pathlib, sys; sys.path.insert(0, sys.argv[1]); from ec_policy.signer import verify_policy_pack; info = verify_policy_pack(sys.argv[2], pathlib.Path(sys.argv[3]).read_bytes()); print('Verified policy pack:', info.get('policy_version'), 'files:', len(info.get('files', {})))" $PolicyRepo $PackPath $PubKey
exit $LASTEXITCODE

