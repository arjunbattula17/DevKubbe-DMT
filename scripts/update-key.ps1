# Faz 52: masaüstü güncellemelerini imzalayan anahtarı üretir (yalnız bir kez, paketleri derleyen bilgisayarda).
# - Özel anahtar parolayla şifreli olarak %USERPROFILE%\.pcc-imza\pcc-guncelleme.key dosyasına yazılır.
# - Parola rastgele üretilir, ekrana yazılmaz; DPAPI ile (yalnız bu Windows kullanıcısı açabilir) parola.dpapi'ye yazılır.
# - Genel anahtar (gizli değil) apps\desktop\src-tauri\tauri.conf.json -> plugins.updater.pubkey'e elle/Claude ile konur.
# Anahtar kaybolursa kurulu uygulamalar yeni paketleri doğrulayamaz: yeni anahtarla bir kez elle kurulum gerekir.
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Security
$root = Split-Path -Parent $PSScriptRoot
$dir = Join-Path $env:USERPROFILE ".pcc-imza"
$key = Join-Path $dir "pcc-guncelleme.key"
$pw = Join-Path $dir "parola.dpapi"
if ((Test-Path $key) -or (Test-Path $pw)) { throw "İmza anahtarı zaten var ($dir); üzerine yazılmaz." }
New-Item -ItemType Directory -Force -Path $dir | Out-Null

$bytes = New-Object byte[] 32
[System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
$password = [Convert]::ToBase64String($bytes)
$enc = [System.Security.Cryptography.ProtectedData]::Protect([Text.Encoding]::UTF8.GetBytes($password), $null, "CurrentUser")
[IO.File]::WriteAllBytes($pw, $enc)

Push-Location (Join-Path $root "apps\desktop")
try {
    $env:TAURI_SIGNING_PRIVATE_KEY_PASSWORD = $password
    $out = & pnpm tauri signer generate --ci -p $password -w $key 2>&1
    if ($LASTEXITCODE -ne 0) { Remove-Item $pw -Force; throw "Anahtar üretilemedi: $out" }
}
finally {
    Remove-Item Env:TAURI_SIGNING_PRIVATE_KEY_PASSWORD -ErrorAction SilentlyContinue
    Pop-Location
}
Write-Host "OK: özel anahtar $key"
Write-Host "Genel anahtar ($key.pub):"
Get-Content "$key.pub" -Raw
