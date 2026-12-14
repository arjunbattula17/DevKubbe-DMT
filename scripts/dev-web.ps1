# Tarayıcıda geliştirme kipi (Rust gerektirmez): çekirdek sabit portta + Vite geliştirme sunucusu.
# Kullanım: scripts\dev-web.ps1 [-DataDir <klasör>]   (varsayılan: geçici geliştirme veri klasörü)
param([string]$DataDir = (Join-Path $env:TEMP "pcc-dev-data"), [int]$Port = 8790)
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$token = "dev-" + [guid]::NewGuid().ToString("N")

$env:PCC_TOKEN = $token
$core = Start-Process -FilePath (Join-Path $root "core\.venv\Scripts\python.exe") `
    -ArgumentList @("-m", "pcc", "--dev", "--port", "$Port", "--data-dir", $DataDir) `
    -WorkingDirectory (Join-Path $root "core") -PassThru -WindowStyle Minimized
Remove-Item Env:\PCC_TOKEN

$env:VITE_PCC_API = "http://127.0.0.1:$Port"
$env:VITE_PCC_TOKEN = $token
Write-Host "Çekirdek: http://127.0.0.1:$Port (pid $($core.Id)) · veri: $DataDir"
Write-Host "Arayüz: http://127.0.0.1:1420"
try {
    Push-Location (Join-Path $root "apps\desktop")
    pnpm dev
}
finally {
    Pop-Location
    if (-not $core.HasExited) { Stop-Process -Id $core.Id -Force }
}
