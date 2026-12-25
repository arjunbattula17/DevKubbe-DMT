# Uygulamanın tamamını derler: çekirdek (PyInstaller) + arayüz (Vite) + kabuk (Tauri) → NSIS kurulum paketi.
# Çıktı: dist\DevKubbe-Setup-<sürüm>.exe (0.7.1'e kadar ProjectControlCenter-Setup-*), SHA256 özeti ve güncelleme imzası (.sig).
# Faz 52: paket scripts\update-key.ps1 ile üretilen anahtarla imzalanır ve yerel veri klasörünün
# guncelleme-giden\ klasörüne konur. Faz 62: bu bilgisayara kurulup DevKubbe o sürümle (yönetici oturumu, sunucu
# kipi) açılınca sunucuya kendiliğinden gönderilir; olmazsa Ayarlar -> Masaüstü güncellemesi -> "Sunucuya gönder".
# Kullanım: scripts\build-app.ps1 -Notes "Bu sürümde ne değişti (Türkçe, kısa)"
# -NoSign: yalnız derler, imzalamaz (dist\ altında .exe + .sha256; giden kutusuna konmaz). Sürüm iş akışı bunu kullanır:
# derleyen iş imza anahtarını hiç görmez, imza ayrı işte atılır (.github\workflows\release.yml). Anahtar gerekmez.
param([string]$Notes = "", [switch]$NoSign)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$root = Split-Path -Parent $PSScriptRoot
$desktop = Join-Path $root "apps\desktop"
$env:Path = (Join-Path $env:USERPROFILE ".cargo\bin") + ";" + $env:Path

# İmza anahtarı: parola DPAPI ile şifreli (yalnız bu Windows kullanıcısı açar); değerler yalnız bu sürecin ortamında.
$keyDir = Join-Path $env:USERPROFILE ".pcc-imza"
$keyFile = Join-Path $keyDir "pcc-guncelleme.key"
$pwFile = Join-Path $keyDir "parola.dpapi"
# Faz 94: anahtar ve parola ortamda verildiyse onlar kullanılır; yerel anahtar klasörü aranmaz.
$fromEnv = -not [string]::IsNullOrWhiteSpace($env:TAURI_SIGNING_PRIVATE_KEY)
if ($NoSign) {
    # Ortamda kalmış anahtar derleme adımlarına (bağımlılık betikleri, build.rs) geçmesin.
    Remove-Item Env:TAURI_SIGNING_PRIVATE_KEY, Env:TAURI_SIGNING_PRIVATE_KEY_PASSWORD -ErrorAction SilentlyContinue
} elseif (-not $fromEnv) {
    if (-not ((Test-Path $keyFile) -and (Test-Path $pwFile))) {
        throw "Güncelleme imza anahtarı yok ($keyDir). İlk kez: scripts\update-key.ps1 (genel anahtar tauri.conf.json'a konur)."
    }
    Add-Type -AssemblyName System.Security
    $env:TAURI_SIGNING_PRIVATE_KEY = Get-Content $keyFile -Raw
    $env:TAURI_SIGNING_PRIVATE_KEY_PASSWORD = [Text.Encoding]::UTF8.GetString(
        [System.Security.Cryptography.ProtectedData]::Unprotect([IO.File]::ReadAllBytes($pwFile), $null, "CurrentUser"))
}

# Faz 83: herkese açık güncelleme sunucusunun adresi (arayüz ve kabuk aynı dosyayı okur). Boşsa indirenler otomatik
# güncellenemez; bilerek boş bırakıldıysa devam edilir, aksi halde dosyayı doldurup yeniden derleyin.
$srcJson = Get-Content (Join-Path $desktop "src\update-source.json") -Raw -Encoding UTF8 | ConvertFrom-Json
if (-not [string]::IsNullOrWhiteSpace($srcJson.github)) {
    Write-Host "[güncelleme] Resmî sürümler: https://github.com/$($srcJson.github)/releases"
} elseif ([string]::IsNullOrWhiteSpace($srcJson.url)) {
    Write-Warning "apps\desktop\src\update-source.json github ve url alanları boş: bu paket herkese açık kaynaktan güncellenmez (yalnız merkezi sunucudan)."
} else {
    Write-Host "[güncelleme] Herkese açık güncelleme sunucusu: $($srcJson.url)"
}

& (Join-Path $PSScriptRoot "build-core.ps1")
if ($LASTEXITCODE -ne 0 -and $null -ne $LASTEXITCODE) { throw "Çekirdek derlenemedi" }

Push-Location $desktop
try {
    Write-Host "[arayüz] Bağımlılıklar kuruluyor (pnpm, kilit dosyasına göre)..."
    pnpm install --frozen-lockfile --silent
    if ($LASTEXITCODE -ne 0) { throw "pnpm install başarısız" }
    Write-Host "[kabuk] Tauri derlemesi (release + NSIS)..."
    if ($NoSign) { pnpm tauri build --no-sign } else { pnpm tauri build }
    if ($LASTEXITCODE -ne 0) { throw "Tauri derlemesi başarısız" }
}
finally {
    Remove-Item Env:TAURI_SIGNING_PRIVATE_KEY, Env:TAURI_SIGNING_PRIVATE_KEY_PASSWORD -ErrorAction SilentlyContinue
    Pop-Location
}

$conf = Get-Content (Join-Path $desktop "src-tauri\tauri.conf.json") -Raw -Encoding UTF8 | ConvertFrom-Json
$version = $conf.version
$setup = Get-ChildItem (Join-Path $desktop "src-tauri\target\release\bundle\nsis") -Filter "*_${version}_x64-setup.exe" | Select-Object -First 1
if (-not $setup) { throw "NSIS kurulum paketi bulunamadı" }

$dist = Join-Path $root "dist"
New-Item -ItemType Directory -Force -Path $dist | Out-Null
$target = Join-Path $dist "DevKubbe-Setup-$version.exe"
Copy-Item $setup.FullName $target -Force
$hash = (Get-FileHash $target -Algorithm SHA256).Hash.ToLower()
"$hash  DevKubbe-Setup-$version.exe" | Set-Content (Join-Path $dist "DevKubbe-Setup-$version.exe.sha256") -Encoding ASCII
if ($NoSign) {
    # Önceki imzalı derlemeden kalan .sig bu dosyaya ait değildir.
    Remove-Item "$target.sig" -Force -ErrorAction SilentlyContinue
    Write-Host ("OK (imzasız): {0} ({1:N1} MB)" -f $target, ((Get-Item $target).Length / 1MB))
    Write-Host "SHA256: $hash"
    return
}
$sigSource = "$($setup.FullName).sig"
if (-not (Test-Path $sigSource)) { throw "Güncelleme imzası (.sig) üretilmedi" }
$signature = (Get-Content $sigSource -Raw).Trim()
Set-Content "$target.sig" $signature -Encoding ASCII -NoNewline
Write-Host ("OK: {0} ({1:N1} MB)" -f $target, ((Get-Item $target).Length / 1MB))
Write-Host "SHA256: $hash"

# CI'da giden kutusu yoktur.
if ($env:GITHUB_ACTIONS -eq "true") { return }

# Gönderilmeye hazır paket (Faz 52). Eski kopyalar dist\ altında durduğu için burada yalnız son paket tutulur.
$dataRoot = if ($env:PCC_DATA_DIR) { $env:PCC_DATA_DIR } else { Join-Path $env:LOCALAPPDATA "ProjectControlCenter" }
$outbox = Join-Path $dataRoot "guncelleme-giden"
New-Item -ItemType Directory -Force -Path $outbox | Out-Null
$name = "DevKubbe-Setup-$version.exe"
Get-ChildItem $outbox -Filter "*-Setup-*.exe" | Where-Object { $_.Name -ne $name -and $_.Name -match '^(DevKubbe|ProjectControlCenter)-Setup-' } | Remove-Item -Force
Copy-Item $target (Join-Path $outbox $name) -Force
if (-not $Notes) { $Notes = "DevKubbe $version" }
$meta = [ordered]@{ version = $version; file = $name; sha256 = $hash; signature = $signature; notes = $Notes;
                    pub_date = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ") }
[IO.File]::WriteAllText((Join-Path $outbox "latest.json"), ($meta | ConvertTo-Json), (New-Object Text.UTF8Encoding($false)))
Write-Host "Gönderilmeye hazır: $outbox (bu bilgisayara kurulup DevKubbe açılınca sunucuya kendiliğinden gider)"
