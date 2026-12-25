# ADR-0002 — Paketleme ve süreç güvenliği

**Durum:** Kabul edildi (2026-10-01)

## Karar
1. **Çekirdek PyInstaller onedir, konsol uygulaması** olarak derlenir (önceki denemenin dersi: onefile her
   açılışta açılır, yavaştır ve antivirüs yanlış alarmına daha açıktır). Windowed kipte `sys.stdout=None`
   olur ve el sıkışma bozulur; pencere kabuk tarafından `CREATE_NO_WINDOW` ile gizlenir.
2. Çekirdek Tauri `bundle.resources` ile `core\` altına kopyalanır (`binaries/pcc-core/ → core/`).
3. **El sıkışma:** çekirdek portu 0'a bağlar (Windows'ta `SO_EXCLUSIVEADDRUSE`), dinlemeye başlar ve stdout'a
   tek satır JSON yazar: `{"event":"ready","port":…,"pid":…,"version":…,"boot_id":…}`.
4. **Token:** kabuk her açılışta 32 baytlık rastgele token üretir; çekirdeğe `PCC_TOKEN` ortam değişkeniyle
   verir (komut satırında görünmez, çekirdek okuduktan sonra ortamdan siler), arayüze yalnızca IPC ile verir.
   Zaten çalışan sürece bağlanılmaz: yalnız kabuğun kendi başlattığı çekirdek kullanılır (portu ele geçiren
   başka bir süreç trafiği alamaz).
5. **Kapanış:** kabuk stdin'e `shutdown` yazar, 6 sn bekler, gerekirse öldürür. Ayrıca:
   - çekirdek ebeveyni izler (`PCC_WATCHDOG=1`, `WaitForSingleObject`),
   - çekirdek kendini `KILL_ON_JOB_CLOSE` bayraklı bir Job Object'e atar (alt süreçler — ileride claude,
     tarayıcılar — çekirdekle birlikte ölür).
6. **Çıkış kodu 75** = yeniden başlatma isteği (yedekten geri yükleme açılışta, DB açılmadan uygulanır).
7. **Kurulum:** NSIS, kullanıcı başına (`currentUser`, yönetici izni yok, güncellemeler UAC'siz), Türkçe.
   Program `%LOCALAPPDATA%\Project Control Center\`, veri `%LOCALAPPDATA%\ProjectControlCenter\`.
   Kaldırıcının "uygulama verisini sil" seçeneği yalnızca uygulama kimliği (`tauri.conf.json` → `identifier`; WebView2 önbelleği)
   klasörlerini siler; kullanıcı verisi her koşulda korunur.
8. **Telemetri:** FastAPI'nin yerleşik OpenTelemetry katmanı açıkça kapatılır
   (`telemetry={... auto_configure: False}`, `OTEL_SDK_DISABLED=true`).

## Bilinen sınırlamalar
- Kod imzalama sertifikası yok → SmartScreen uyarısı (Faz 18'de karar).
- Updater altyapısı Faz 18'de açılacak.
