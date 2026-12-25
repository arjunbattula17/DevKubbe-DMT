# ADR-0001 — Teknoloji yığını: Tauri 2 + React/TS + Python çekirdek (sidecar) + SQLite

**Durum:** Kabul edildi (2026-10-01, kullanıcı onaylı) · **Kapı testi:** geçti

## Bağlam
- Mevcut GSC kodu Python (gsc-panel). Tarama, HTML, görsel, rapor ekosistemi Python'da güçlü.
- Kullanıcı küçük, hızlı, profesyonel bir EXE istiyor; gereksiz ağır Electron istemiyor.
- Aynı mimari (Tauri 2 + Python FastAPI sidecar) önceki bir projede denendi; kabuğun süreç yönetimi oradan uyarlandı.
- Başlangıçta Rust yarım kuruluydu ve Windows SDK x64 eksikti.

## Karar
- Kabuk: **Tauri 2** (tepsi, tek örnek, autostart, bildirim, imzalı updater, NSIS resmi eklentileri).
- Arayüz: React 19 + TypeScript 6.0 + Vite 8 + Tailwind v4 + TanStack Query + React Router (hash).
- Çekirdek: Python 3.13 (uv) + FastAPI/uvicorn, ayrı süreç; PyInstaller **onedir**.
- Veri: SQLite (stdlib sqlite3, WAL, STRICT, `BEGIN IMMEDIATE`, sha256'lı numaralı migration).
- Kimlik bilgileri: Windows DPAPI (CryptProtectData) şifreli bloblar.

## Kapı testi (2026-10-01)
Windows 11 SDK eklendi, rustup 1.98.1, uv + Python 3.13.15 kuruldu. Boş Tauri uygulaması derlendi
(EXE 3,3 MB, NSIS 1,17 MB), sessiz kurulum / kısayollar / tek örnek / kaldırma doğrulandı.
Electron yedeğine gerek kalmadı.

## Sonuçlar
- İki çalışma zamanı (Rust kabuk + Python çekirdek): süreç yaşam döngüsü `sidecar.rs` + `watchdog.py` +
  Windows Job Object ile yönetilir.
- Arayüz kabuktan bağımsızdır (`ShellBridge`): tarayıcıda geliştirme kipi Rust gerektirmez.
