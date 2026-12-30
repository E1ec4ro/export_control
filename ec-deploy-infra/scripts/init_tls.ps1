$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$CertDir = Join-Path $RepoRoot "nginx\certs"
$CertPath = Join-Path $CertDir "server.crt"
$KeyPath = Join-Path $CertDir "server.key"

if ((Test-Path $CertPath) -and (Test-Path $KeyPath)) {
    Write-Output "TLS certificates already exist in $CertDir"
    exit 0
}

if (-not (Test-Path $CertDir)) {
    New-Item -ItemType Directory -Path $CertDir -Force | Out-Null
}

$OpenSslCmd = Get-Command openssl -ErrorAction SilentlyContinue
if ($null -eq $OpenSslCmd -and (Test-Path "C:\Program Files\Git\usr\bin\openssl.exe")) {
    $OpenSslCmd = Get-Command "C:\Program Files\Git\usr\bin\openssl.exe"
}
if ($null -ne $OpenSslCmd) {
    & $OpenSslCmd.Source req -x509 -nodes -newkey rsa:2048 -days 365 -keyout $KeyPath -out $CertPath -subj "/CN=localhost" -addext "subjectAltName=DNS:localhost,IP:127.0.0.1"
    if ($LASTEXITCODE -ne 0) {
        throw "openssl failed to generate TLS certificates"
    }
} else {
    & python -c "import ipaddress, datetime, pathlib, sys; from cryptography import x509; from cryptography.x509.oid import NameOID; from cryptography.hazmat.primitives import hashes, serialization; from cryptography.hazmat.primitives.asymmetric import rsa; key = rsa.generate_private_key(public_exponent=65537, key_size=2048); name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'localhost')]); now = datetime.datetime.now(datetime.timezone.utc); cert = x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now).not_valid_after(now + datetime.timedelta(days=365)).add_extension(x509.SubjectAlternativeName([x509.DNSName('localhost'), x509.IPAddress(ipaddress.ip_address('127.0.0.1'))]), critical=False).sign(key, hashes.SHA256()); pathlib.Path(sys.argv[1]).write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption())); pathlib.Path(sys.argv[2]).write_bytes(cert.public_bytes(serialization.Encoding.PEM))" $KeyPath $CertPath
    if ($LASTEXITCODE -ne 0) {
        throw "python cryptography fallback failed to generate TLS certificates"
    }
}

Write-Output "Generated self-signed TLS certificate at $CertPath"
