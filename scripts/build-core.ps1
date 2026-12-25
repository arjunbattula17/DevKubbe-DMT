# Python çekirdeğini PyInstaller (onedir) ile paketler ve Tauri kaynak klasörüne kopyalar.
# Çıktı: apps\desktop\src-tauri\binaries\pcc-core\pcc-core.exe (+ _internal\)
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$core = Join-Path $root "core"
$uv = Join-Path $env:USERPROFILE ".local\bin\uv.exe"
if (-not (Test-Path $uv)) { $uv = "uv" }

Push-Location $core
try {
    Write-Host "[1/3] Bağımlılıklar eşitleniyor (uv)..."
    # --locked: uv.lock pyproject.toml ile uyuşmuyorsa sessizce yeniden çözmek yerine durur.
    & $uv sync --locked --python 3.13 --extra speech --quiet
    if ($LASTEXITCODE -ne 0) { throw "uv sync başarısız (uv.lock güncel değilse core klasöründe: uv lock)" }

    Write-Host "[2/3] PyInstaller ile paketleniyor..."
    & $uv run --locked --extra speech --quiet pyinstaller pcc-core.spec --noconfirm --clean --log-level WARN
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller başarısız" }
}
finally { Pop-Location }

$src = Join-Path $core "dist\pcc-core"
$dest = Join-Path $root "apps\desktop\src-tauri\binaries\pcc-core"
Write-Host "[3/3] Tauri kaynak klasörüne kopyalanıyor: $dest"
if (Test-Path $dest) { Remove-Item -Recurse -Force $dest }
New-Item -ItemType Directory -Force -Path (Split-Path $dest) | Out-Null
Copy-Item -Recurse $src $dest

# Paket içeriği: migration'lar, hazır stratejiler, motor örnek paketi ve örnek sayfalar pakette olmalı
# (eksikse sessizce kaybolurlar).
$needed = @(
    "_internal\pcc\db\baseline.sql",
    "_internal\pcc\locales\en.json",
    "_internal\pcc\strategy\builtin\blog-makale-1.0.0.yaml",
    "_internal\pcc\strategy\builtin\genel-seo-1.1.0.yaml",
    "_internal\pcc\rules\suite\text_length.yaml",
    "_internal\pcc\rules\suite\indexable.yaml",
    "_internal\pcc\rules\fixtures\blog-tam.html",
    "_internal\faster_whisper\assets\silero_vad_v6.onnx"
)
# Kaynaktaki her migration pakette olmalı (açık depoda yalnız baseline sonrası dosyalar bulunur).
foreach ($sql in Get-ChildItem (Join-Path $core "src\pcc\db\migrations") -Filter *.sql) {
    $needed += "_internal\pcc\db\migrations\" + $sql.Name
}
foreach ($need in $needed) {
    if (-not (Test-Path (Join-Path $dest $need))) { throw "Pakette eksik dosya: $need" }
}
# Kural motoru öz-testi: paketlenmiş çekirdek (Lexbor ayrıştırıcı, regex, dedektörler) örnek paketini geçmeli.
$selftest = & (Join-Path $dest "pcc-core.exe") --rules-selftest
if ($LASTEXITCODE -ne 0) { throw "Paketlenmiş kural motoru öz-testi başarısız: $selftest" }
Write-Host "Kural motoru öz-testi: $selftest"
# Tarayıcı öz-testi: zstd, expat/gzip, ayrıştırıcı ve HTTP istemcisi (truststore) pakette çalışmalı; ağa çıkmaz.
$crawltest = & (Join-Path $dest "pcc-core.exe") --crawl-selftest
if ($LASTEXITCODE -ne 0) { throw "Paketlenmiş tarayıcı öz-testi başarısız: $crawltest" }
Write-Host "Tarayıcı öz-testi: $crawltest"
# Sesle yazma öz-testi: faster-whisper, CTranslate2 DLL'leri ve VAD (onnx) pakette yüklenmeli; model gerekmez.
$speechtest = & (Join-Path $dest "pcc-core.exe") --speech-selftest
if ($LASTEXITCODE -ne 0) { throw "Paketlenmiş sesle yazma öz-testi başarısız: $speechtest" }
Write-Host "Sesle yazma öz-testi: $speechtest"
# Duman testi: paketlenmiş çekirdek OpenAPI şemasını üretebilmeli (geçici veri klasörüyle).
$tmp = Join-Path $env:TEMP ("pcc-core-smoke-" + [guid]::NewGuid().ToString("N"))
$out = & (Join-Path $dest "pcc-core.exe") --data-dir $tmp --print-openapi
if ($LASTEXITCODE -ne 0 -or -not ($out -match '"openapi"')) { throw "Paketlenmiş çekirdek duman testi başarısız" }
Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
# Komut satırı (sunucu yönetimi) pakette çalışmalı: Türkçe yardım ve anahtar üretimi.
$help = (& (Join-Path $dest "pcc-core.exe") --help) -join "`n"
if (-not ($help -match "kullanım" -and $help -match "secret-key")) { throw "Paketlenmiş komut satırı yardımı eksik" }
# Anahtar stdout'a, uyarı notu stderr'e yazılır; PowerShell 5 stderr satırını hata saymasın.
$ErrorActionPreference = "Continue"
$key = & (Join-Path $dest "pcc-core.exe") secret-key 2>$null
$ErrorActionPreference = "Stop"
if ($LASTEXITCODE -ne 0 -or "$key".Trim().Length -lt 40) { throw "Paketlenmiş çekirdek anahtar üretemedi" }
$size = (Get-ChildItem -Recurse $dest | Measure-Object -Property Length -Sum).Sum / 1MB
Write-Host ("OK: pcc-core paketlendi ({0:N1} MB)" -f $size)
