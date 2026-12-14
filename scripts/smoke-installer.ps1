# Kurulum paketi duman testi (Faz 1 kabul kriterleri):
#  sessiz kurulum → açılış → çekirdek hazır → yetkisiz istek reddi → kabuk öldürülünce yetim süreç kalmaması
#  → Defender taraması → kaldırma (veri korunur) → yeniden kurulum (eski veri görünür).
# Kurulum/kaldırma PowerShell'den ve bitmesi beklenerek yapılır (NSIS kaldırıcısı kendini geçici klasöre kopyalar).
param([string]$Setup = "")
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
if (-not $Setup) {
    $Setup = (Get-ChildItem (Join-Path $root "dist") -Filter "DevKubbe-Setup-*.exe" | Sort-Object LastWriteTime | Select-Object -Last 1).FullName
}
# 0.7.2'den beri program DevKubbe adıyla kurulur; veri klasörü eski adla kalır.
$instDir = Join-Path $env:LOCALAPPDATA "DevKubbe"
$dataDir = Join-Path $env:LOCALAPPDATA "ProjectControlCenter"
$exe = Join-Path $instDir "DevKubbe.exe"
$results = [ordered]@{}

function Check($name, [bool]$ok, $detail = "") {
    $script:results[$name] = $ok
    $mark = if ($ok) { "GEÇTİ " } else { "KALDI " }
    Write-Host ("[{0}] {1} {2}" -f $mark, $name, $detail) -ForegroundColor $(if ($ok) { "Green" } else { "Red" })
}

function Wait-Until([scriptblock]$cond, [int]$seconds) {
    $end = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $end) { if (& $cond) { return $true }; Start-Sleep -Milliseconds 500 }
    return $false
}

function Install() {
    $p = Start-Process -FilePath $Setup -ArgumentList "/S" -Wait -PassThru
    return $p.ExitCode -eq 0 -and (Test-Path $exe)
}

function Uninstall() {
    $u = Join-Path $instDir "uninstall.exe"
    if (-not (Test-Path $u)) { return $true }
    Start-Process -FilePath $u -ArgumentList "/S" -Wait | Out-Null
    return (Wait-Until { -not (Test-Path $exe) } 60)
}

function Core-Port() {
    $log = Join-Path $dataDir "logs\core.jsonl"
    if (-not (Test-Path $log)) { return $null }
    $line = Get-Content $log -Encoding UTF8 | Where-Object { $_ -match "Çekirdek hazır: 127\.0\.0\.1:(\d+)" } | Select-Object -Last 1
    if ($line -match "127\.0\.0\.1:(\d+)") { return [int]$Matches[1] }
    return $null
}

Write-Host "Kurulum paketi: $Setup"
Get-Process DevKubbe, ProjectControlCenter, pcc-core -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep 1

# 1) Sessiz kurulum (yönetici izni gerektirmemeli)
Check "Sessiz kurulum (yönetici izni olmadan)" (Install)
Check "Çekirdek dosyaları kurulumda" (Test-Path (Join-Path $instDir "core\pcc-core.exe"))

# 2) Açılış ve çekirdeğin hazır olması
$logBefore = if (Test-Path (Join-Path $dataDir "logs\core.jsonl")) { (Get-Item (Join-Path $dataDir "logs\core.jsonl")).Length } else { 0 }
Start-Process -FilePath $exe | Out-Null
$ready = Wait-Until { (Get-Process pcc-core -ErrorAction SilentlyContinue) -and ((Get-Item (Join-Path $dataDir "logs\core.jsonl") -ErrorAction SilentlyContinue).Length -gt $logBefore) -and (Core-Port) } 60
Check "Uygulama açıldı ve çekirdek hazır" $ready
$port = Core-Port
if ($port) {
    try { Invoke-WebRequest -Uri "http://127.0.0.1:$port/api/health/live" -UseBasicParsing -TimeoutSec 5 | Out-Null; $code = 200 }
    catch { $code = [int]$_.Exception.Response.StatusCode }
    Check "Tokensız API isteği reddediliyor (401)" ($code -eq 401) "port $port"
}

# 3) İkinci açılış yeni süreç oluşturmamalı
Start-Process -FilePath $exe | Out-Null
Start-Sleep 3
Check "Tek örnek (ikinci açılış yeni süreç açmaz)" (@(Get-Process DevKubbe -ErrorAction SilentlyContinue).Count -eq 1)

# 4) Kabuk öldürülünce çekirdek de kapanmalı (watchdog + Job Object)
Get-Process DevKubbe | Stop-Process -Force
$orphanFree = Wait-Until { -not (Get-Process pcc-core -ErrorAction SilentlyContinue) } 10
Check "Kabuk öldürülünce yetim çekirdek kalmıyor" $orphanFree

# 5) Defender taraması
$mp = Join-Path $env:ProgramFiles "Windows Defender\MpCmdRun.exe"
if (Test-Path $mp) {
    & $mp -Scan -ScanType 3 -File $instDir -DisableRemediation | Out-Null
    Check "Windows Defender taraması temiz" ($LASTEXITCODE -eq 0) "(çıkış kodu $LASTEXITCODE)"
} else { Write-Host "[ATLANDI] Defender bulunamadı" }

# 6) Kaldırma: program gider, veri kalır
$dbPath = Join-Path $dataDir "data\pcc.db"
Check "Kaldırma tamamlandı" (Uninstall)
Check "Kaldırmadan sonra kullanıcı verisi korunuyor" (Test-Path $dbPath)

# 7) Yeniden kurulum: eski veri görünür
Check "Yeniden kurulum" (Install)
Start-Process -FilePath $exe | Out-Null
Check "Yeniden açılış (eski veritabanıyla)" (Wait-Until { (Get-Process pcc-core -ErrorAction SilentlyContinue) -and (Core-Port) } 60)

$failed = @($results.GetEnumerator() | Where-Object { -not $_.Value })
Write-Host ""
if ($failed.Count -gt 0) { Write-Host "Başarısız: $($failed.Count) adım" -ForegroundColor Red; exit 1 }
Write-Host "Tüm duman testleri geçti. Uygulama kurulu ve açık bırakıldı." -ForegroundColor Green
