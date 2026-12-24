# Tüm kalite kontrolleri tek komutta: ruff + pytest (çekirdek), tsc + eslint + vitest (arayüz), cargo check + test (kabuk).
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
$uv = Join-Path $env:USERPROFILE ".local\bin\uv.exe"
if (-not (Test-Path $uv)) { $uv = "uv" }
$env:Path = (Join-Path $env:USERPROFILE ".cargo\bin") + ";" + $env:Path
$env:PYTHONIOENCODING = "utf-8"
$failed = @()

function Step($name, [scriptblock]$block) {
    Write-Host "`n=== $name ===" -ForegroundColor Cyan
    & $block
    if ($LASTEXITCODE -ne 0) { $script:failed += $name; Write-Host "BAŞARISIZ: $name" -ForegroundColor Red }
    else { Write-Host "Geçti: $name" -ForegroundColor Green }
}

Step "sürüm senkronu" {
    $v1 = (Get-Content (Join-Path $root "package.json") -Raw | ConvertFrom-Json).version
    $v2 = (Get-Content (Join-Path $root "apps\desktop\package.json") -Raw | ConvertFrom-Json).version
    $v3 = (Get-Content (Join-Path $root "apps\desktop\src-tauri\tauri.conf.json") -Raw | ConvertFrom-Json).version
    $cargoText = Get-Content (Join-Path $root "apps\desktop\src-tauri\Cargo.toml") -Raw
    $v4 = [regex]::Match($cargoText, '(?m)^version\s*=\s*"([^"]+)"').Groups[1].Value
    $versions = @($v1, $v2, $v3, $v4)
    Write-Host "package.json=$v1 desktop/package.json=$v2 tauri.conf.json=$v3 Cargo.toml=$v4"
    if (($versions | Select-Object -Unique).Count -ne 1) {
        Write-Host "Sürüm numaraları uyuşmuyor." -ForegroundColor Red
        $global:LASTEXITCODE = 1
    } else {
        $global:LASTEXITCODE = 0
    }
}

Push-Location (Join-Path $root "core")
Step "ruff" { & $uv run --quiet ruff check src tests }
Step "pytest" { & $uv run --extra speech --quiet pytest -q -p no:cacheprovider }
# Migration numaraları tekrarsız/boşluksuz (Faz 46; CI'da ayrıca ana dala göre değiştirilmiş migration aranır)
Step "migration" { & $uv run --quiet python (Join-Path $root "scripts\check_migrations.py") }
# Faz 90: baseline.sql eski migration'ların birleşik şemasıyla aynı olmalı; Faz 89: sürüm her dosyada aynı
Step "baseline" { & $uv run --quiet python (Join-Path $root "scripts\make_baseline.py") --check }
Step "lisans başlıkları (SPDX)" { & $uv run --quiet python (Join-Path $root "scripts\license_headers.py") --check }
Step "kişisel iz (açık depo)" { & $uv run --quiet python (Join-Path $root "scripts\check_personal_traces.py") }
Step "çekirdek İngilizce katalog" { & $uv run --quiet python (Join-Path $root "scripts\extract_core_messages.py") --check }
Step "sürüm (tüm dosyalar)" { & $uv run --quiet python (Join-Path $root "scripts\bump_version.py") --check }
Pop-Location

# Faz 83: herkese açık güncelleme sunucusu (ayrı küçük proje, kendi ortamı)
Push-Location (Join-Path $root "update-server")
Step "güncelleme sunucusu (ruff)" { & $uv run --quiet ruff check src tests }
Step "güncelleme sunucusu (pytest)" { & $uv run --quiet pytest -q -p no:cacheprovider }
Pop-Location

Push-Location (Join-Path $root "apps\desktop")
Step "tsc" { pnpm exec tsc --noEmit -p tsconfig.json }
Step "tsc (testler)" { pnpm exec tsc --noEmit -p tsconfig.test.json }
Step "eslint" { pnpm exec eslint src --max-warnings 0 }
Step "vitest" { pnpm exec vitest run --reporter=dot }
Pop-Location

Push-Location (Join-Path $root "apps\desktop\src-tauri")
Step "cargo check" { cargo check --quiet }
# Bağlantı profili ve oturum belirteci (Windows Kimlik Bilgisi Yöneticisi gidiş-dönüşü; deneme kaydı silinir)
Step "cargo test" { cargo test --lib --quiet }
Pop-Location

if ($failed.Count -gt 0) {
    Write-Host "`nBaşarısız adımlar: $($failed -join ', ')" -ForegroundColor Red
    exit 1
}
Write-Host "`nTüm kontroller geçti." -ForegroundColor Green
