# Sunucu kipi uçtan uca deneme — YALNIZCA bu bilgisayarda (Docker Desktop); hiçbir uzak sunucuya dokunmaz.
# 1) Sunucu imajını derler  2) yerel deneme konteynerini sıfırdan kurar (yalnızca 127.0.0.1:18080)
# 3) ilk yöneticiyi komut satırıyla ekler  4) web arayüzünü Edge ile dener (giriş + 2FA + kullanıcı ekleme)
# 5) yerel ajanı gerçek bir masaüstü çekirdeğiyle dener (sahte gsc.db)  6) konteyneri ve birimini siler (-Keep yoksa)
# Kullanım: scripts\server-e2e.ps1 [-NoBuild] [-Keep] [-CaptureDir <klasör>]
param([switch]$NoBuild, [switch]$Keep, [string]$CaptureDir = (Join-Path $env:TEMP "pcc-sunucu-ekran"))
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$version = (Get-Content (Join-Path $root "package.json") -Raw | ConvertFrom-Json).version
$image = "pcc-sunucu:$version"
$work = Join-Path $env:TEMP "pcc-sunucu-e2e"
New-Item -ItemType Directory -Force -Path $work | Out-Null
$envFile = Join-Path $work "yerel-deneme.env"
$totpFile = Join-Path $work "yonetici-totp.json"
$env:PYTHONIOENCODING = "utf-8"

# docker compose ilerleme satırlarını stderr'e yazar; PowerShell bunları hata saymasın.
function Invoke-Quiet([scriptblock]$Block) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try { & $Block 2>&1 | Out-Null } finally { $ErrorActionPreference = $previous }
}

Push-Location $root
try {
    if (-not $NoBuild) {
        Write-Host "=== İmaj derleniyor: $image ===" -ForegroundColor Cyan
        docker build --target runtime -t $image .
        if ($LASTEXITCODE -ne 0) { throw "İmaj derlenemedi" }
    }
    # Her denemede yeni anahtar ve yeni yönetici parolası (yalnızca bu denemenin geçici klasöründe).
    $key = (docker run --rm $image secret-key 2>$null | Select-Object -First 1).Trim()
    if ($key.Length -lt 40) { throw "Anahtar üretilemedi" }
    $password = "Yerel-Deneme-" + [guid]::NewGuid().ToString("N").Substring(0, 16)
    Set-Content -Path $envFile -Value "PCC_PUBLIC_URL=http://localhost:18080`nPCC_SECRET_KEY=$key" -Encoding ascii -NoNewline
    Remove-Item $totpFile -ErrorAction SilentlyContinue
    $compose = @("compose", "-p", "pcc-e2e", "-f", "docker-compose.yml", "-f", "docker-compose.yerel.yml", "--env-file", $envFile)

    Write-Host "=== Yerel deneme konteyneri (127.0.0.1:18080) ===" -ForegroundColor Cyan
    Invoke-Quiet { docker @compose down -v }
    $env:PCC_VERSION = $version
    Invoke-Quiet { docker @compose up -d --no-build }
    if ($LASTEXITCODE -ne 0) { throw "Konteyner başlatılamadı" }
    $deadline = (Get-Date).AddSeconds(90)
    do {
        Start-Sleep -Seconds 2
        $health = docker inspect -f "{{.State.Health.Status}}" pcc-e2e-pcc-1 2>$null
    } until ($health -eq "healthy" -or (Get-Date) -gt $deadline)
    if ($health -ne "healthy") { docker @compose logs --tail 50; throw "Konteyner sağlıklı duruma geçmedi" }

    Write-Host "=== İlk yönetici (komut satırı) ===" -ForegroundColor Cyan
    docker @compose exec -T -e "PCC_NEW_PASSWORD=$password" pcc pcc-core user add murat --role admin --display-name "Test Yönetici"
    if ($LASTEXITCODE -ne 0) { throw "Yönetici eklenemedi" }

    $env:PCC_SERVER = "http://localhost:18080"
    $env:PCC_ADMIN_USER = "murat"
    $env:PCC_ADMIN_PASSWORD = $password
    $env:CAPTURE_DIR = $CaptureDir
    $env:SECRET_OUT = $totpFile
    $env:PCC_TOTP_FILE = $totpFile

    Write-Host "=== Web arayüzü (Edge) ===" -ForegroundColor Cyan
    Push-Location (Join-Path $root "apps\desktop")
    node tests/e2e/server-ui.mjs
    $uiCode = $LASTEXITCODE
    Pop-Location

    Write-Host "=== Yerel ajan + güvenlik denetimleri (gerçek ağ) ===" -ForegroundColor Cyan
    & (Join-Path $root "core\.venv\Scripts\python.exe") (Join-Path $root "scripts\e2e\sunucu_ajan.py")
    $agentCode = $LASTEXITCODE

    if ($uiCode -ne 0 -or $agentCode -ne 0) { docker @compose logs --tail 80; throw "Uçtan uca deneme başarısız (arayüz=$uiCode, ajan=$agentCode)" }
    Write-Host "`nSunucu kipi uçtan uca deneme geçti. Ekran görüntüleri: $CaptureDir" -ForegroundColor Green
}
finally {
    if (-not $Keep) {
        Invoke-Quiet { docker compose -p pcc-e2e -f docker-compose.yml -f docker-compose.yerel.yml --env-file $envFile down -v }
        Remove-Item $envFile, $totpFile -ErrorAction SilentlyContinue
    }
    Remove-Item Env:\PCC_ADMIN_PASSWORD -ErrorAction SilentlyContinue
    Pop-Location
}
