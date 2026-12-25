<div align="center">

<img src="devkubbe.png" width="120" alt="DevKubbe logosu">

# DevKubbe

**Site ve uygulama portföyünüz için görev merkezi — kendi sunucunuzda, bakımı yapay zekâ destekli.**

[![Lisans: MIT](https://img.shields.io/github/license/kubilaytinmaz/DevKubbe-DMT)](LICENSE)
[![Son sürüm](https://img.shields.io/github/v/release/kubilaytinmaz/DevKubbe-DMT?include_prereleases&sort=semver)](https://github.com/kubilaytinmaz/DevKubbe-DMT/releases)
[![CI](https://img.shields.io/github/actions/workflow/status/kubilaytinmaz/DevKubbe-DMT/ci.yml?branch=main&label=CI)](https://github.com/kubilaytinmaz/DevKubbe-DMT/actions/workflows/ci.yml)
[![GitHub yıldızları](https://img.shields.io/github/stars/kubilaytinmaz/DevKubbe-DMT?style=flat)](https://github.com/kubilaytinmaz/DevKubbe-DMT/stargazers)

[Belgeler](docs/getting-started.md) · [Hızlı başlangıç](#hizli-baslangic) · [Yol haritası](#yol-haritasi) · [Katkı](CONTRIBUTING.md) · [English](README.md)

</div>

<!-- screenshot: docs/assets/screenshot-dashboard.png (to be added) -->

> **Durum:** **beta** (0.9.x). Bugün Windows masaüstü uygulaması + Linux Docker sunucusu;
> macOS ve Linux masaüstü sürümleri planlanıyor.

## 💡 Neden DevKubbe

Çok sayıda site ve uygulama yönetmek; çok sayıda panel, çok sayıda depo ve sessizce bozulan bir sürü küçük şey demek.
DevKubbe hepsini tek yerden izler: sitelerinizi tanımladığınız strateji ve kurallara göre tarar, eksikleri bulgu ve
göreve dönüştürür, isteğiniz üzerine bir yapay zekâ asistanına (Claude Code) düzeltme hazırlatır — ve ardından
düzeltmenin gerçekten yerine oturduğunu **yeniden kontrol eder**.

```
STRATEJİ → KURAL → TARAMA → BULGU → GÖREV → İŞLEM → TEKRAR KONTROL → DOĞRULAMA → ETKİ → GEÇMİŞ
```

**DevKubbe**, isteğe bağlı olarak kendi barındırdığınız bir ekip sunucusuyla (Linux, Docker) çalışan bir Windows
masaüstü uygulamasıdır. Verileriniz kendi bilgisayarınızda ya da kendi sunucunuzda kalır. **Bir SaaS değildir**,
kiralık tarayıcı da değildir — yalnızca sizin eklediğiniz siteleri tarar ve bilerek nazik davranır:

- yalnızca `GET` isteği gönderir, kendini açık bir User-Agent ile tanıtır; `robots.txt` kurallarına uyar;
- **sunucu başına en çok 2 eşzamanlı istek**, aynı sunucuya istekler arasında en az **1 saniye** (aynı sunucudaki
  projeler tek bütçeyi paylaşır);
- tam tarama gece penceresinde yapılır; gündüz yalnızca ana sayfa erişilebilirliği, SSL ve sizin istediğiniz sayfalar
  kontrol edilir.

## ✨ Özellikler

### 🧭 Günlük işler
- **Günlük brifing** — ana sayfanın varsayılan görünümü: zamanı gelen işler, alarmlar, onay bekleyenler, push bekleyen
  depolar, 7 günlük tıklama değişimi, okunmamış bildirimler. Ölçülemeyen kaynak "okunamadı" görünür, asla "her şey
  yolunda" değil.
- **Kontrol takvimi** — her projenin `.claude/takvim.json` dosyasından okunan tarihli takip işleri (ölçümler, deploy
  sonrası kontroller, hatırlatmalar); "senin işlerin", "Claude'un işleri" ve ölçümler olarak ayrılır.
- **Bildirimler** ve **Gelen mesajlar** (sitelerinizden toplanan mesajlar).

### 📝 Blog ve içerik
- **Blog Merkezi** — depolarınızdaki taslak ve yayındaki yazılar, yayın kontrol listesi, kapak görselleri, kırık
  bağlantılar için canlı kontrol.
- **Gündem Radarı** — seçtiğiniz kaynakları okur (yalnızca GET, `robots.txt`'e uyarak) ve her sitenin makale
  stratejisine göre kalıcı rehber yazıları ya da mevcut yazılara güncelleme önerir.
- **Görseller** — sitelerinizdeki görsellerin denetimi.

### 🚀 Yayın ve dizine ekleme
- **Yayın Merkezi** — yerel Git depoları, bekleyen push'lar ve Coolify deploy'ları (salt okunur; yöneticiler için
  ayrıca açık onaylı "yeniden dağıt").
- **İndeksleme** — Google Search Console, Bing ve Yandex dizin durumu, site haritaları ve IndexNow.
- **Uygulama mağazası izleme** — Google Play ve App Store Connect uygulamaları, durumları ve yorumları.

### 📈 Trafik ve SEO
- **Trafik** — site ve sayfa bazında Search Console performansı.
- **Büyüme deneyleri** — etkisi site geneli bir kontrol grubuna göre ölçülen tek değişkenli denemeler (başlık + meta
  açıklama ya da gövde). Beklenen kazanç tahmin olarak etiketlenir.
- **SEO çalışmaları**, **değişiklikler** (ham HTML'e değil anlamlı sayfa alanlarına bakan değişim algılama) ve
  **raporlar**.
- **Kontroller** — güvenlik, performans, GEO ve arayüz testleri tek sayfada.

### ✅ Bulgular ve kontrol
- **Bulgular ve görevler** — stratejilerden (YAML) kural motoruyla üretilir; dedektör kataloğu kendi kendini test eder.
- **Kontrol kuyruğu** — koyu/açık × mobil/tablet/masaüstü olarak bakılacak sayfalar; hiçbir şey kendiliğinden "tamam"
  olmaz.

### 🖥️ Terminaller
- Yapay zekâ komut satırı araçları (Claude Code, Codex, Gemini, OpenCode, Qwen Code, GitHub Copilot, Amp, Aider) ve
  kabuklar (PowerShell, Komut İstemi, Git Bash, WSL) için sekmeli, bölünebilir yerleşik terminal. Oturumlar DevKubbe'ye
  bağlıdır ve onunla birlikte kapanır; yazılan tuşlar ve çıktı asla kaydedilmez. Yalnızca masaüstünde.

### 👥 Ekip
- Ekip sunucusunda: kullanıcılar, roller (yönetici / düzenleyici / izleyici), proje üyeliği, 2FA.

### ⚙️ Sistem
- **Kurulum** — adım adım başlangıç: klasörden proje ekleme (DevKubbe klasöre hiçbir şey yazmaz), hızlı kurallar,
  Search Console, hosting (Coolify, cPanel/WHM, Plesk, DirectAdmin — salt okunur), ekip sunucusu, araçlar,
  güncellemeler.
- **Sistem durumu**, **işler**, **ayarlar**, **yedekler** (geçici kopyada haftalık geri yükleme denemesiyle) ve her
  kullanıcı ve sistem işleminin tutulduğu eksiksiz **denetim kaydı**.

<a id="hizli-baslangic"></a>

## 🚀 Hızlı başlangıç

### Masaüstü (Windows)

Kurulum dosyasını [GitHub Releases](https://github.com/kubilaytinmaz/DevKubbe-DMT/releases) sayfasından indirin.
Kullanıcı başına kurulur, yönetici izni gerekmez.

> Kurulum dosyası henüz kod imzalı değildir; bu yüzden Windows SmartScreen bir uyarı gösterir ("Ek bilgi" → "Yine de
> çalıştır"). Kod imzalama eklenince bu uyarı kalkacaktır.

Sonraki sürümler uygulama içinden, GitHub Releases üzerinden gelir. Güncelleme paketleri imzalıdır; uygulama imzası
tutmayan paketi kurmaz.

### Ekip sunucusu (Docker)

```bash
docker compose -f docker-compose.quickstart.yml up -d
docker compose -f docker-compose.quickstart.yml exec devkubbe pcc-core user add admin --role admin
```

Ardından masaüstü uygulamasını `http://localhost:8080` adresine bağlayın (**Ayarlar > DevKubbe sunucusu**). Sunucu
anahtarı ilk açılışta veri biriminin içinde (`secret.key`) üretilir — bu dosyayı verilerinizden **ayrı** yedekleyin; o
olmadan saklanan gizli değerler çözülemez. HTTPS arkasındaki gerçek bir sunucu için `docker-compose.yml` dosyasını
kullanın ve [docs/self-hosting.md](docs/self-hosting.md) kılavuzunu izleyin. Sunucu imajları GHCR'de yayımlanır.

## 📚 Belgeler

Belgeler İngilizcedir.

| Konu | Bağlantı |
|---|---|
| Başlangıç | [docs/getting-started.md](docs/getting-started.md) |
| Ekip sunucusunu kendiniz barındırma | [docs/self-hosting.md](docs/self-hosting.md) |
| Masaüstü uygulaması | [docs/desktop.md](docs/desktop.md) |
| Entegrasyonlar (Search Console, Bing/Yandex, Coolify, GitHub, hosting panelleri, uygulama mağazaları) | [docs/integrations/README.md](docs/integrations/README.md) |
| Yapay zekâ asistanları | [docs/integrations/ai-assistants.md](docs/integrations/ai-assistants.md) |
| Terminaller | [docs/terminals.md](docs/terminals.md) |
| Takvim dosyaları | [docs/calendar-files.md](docs/calendar-files.md) |
| Mimari | [docs/architecture.md](docs/architecture.md) |
| DevKubbe'yi genişletme | [docs/extending.md](docs/extending.md) |
| Güvenlik modeli | [docs/security-model.md](docs/security-model.md) |
| Güncelleme sunucusu | [docs/update-server.md](docs/update-server.md) |
| Kurulum profilleri | [profiles/README.md](profiles/README.md) |
| Değişiklik günlüğü | [CHANGELOG.md](CHANGELOG.md) |

## 🧪 Deneysel özellikler

Google, Search Console ve Play Console'daki bazı işlemler ("Dizine eklenmesini iste", "Düzeltmeyi doğrula", bazı Play
Console sayfalarını okuma) için API sunmaz. DevKubbe bunları bir Chrome profilini yöneterek yapabilir; ancak bu tür
arayüz otomasyonu Google'ın kullanım koşullarına aykırı sayılabilir. Bu yüzden **varsayılan olarak kapalıdır**.
Sorumluluk size ait olmak üzere **Ayarlar > Genel > Deneysel özellikler** bölümünden açabilirsiniz.

## 🤖 Yapay zekâ asistanları

- DevKubbe bir yapay zekâ modeliyle birlikte gelmez. [Claude Code](https://docs.claude.com/en/docs/claude-code) komut
  satırı aracını kendiniz kurar ve oturum açarsınız; isteğe bağlı olarak başlık çevirisi gibi küçük işler için yerel bir
  [Ollama](https://ollama.com/) modeli kullanılır.
- Otomasyonlar yalnızca bir düğmeye bastığınızda ya da proje bazında açtığınızda çalışır.
- Claude oturumları kısıtlı araçlarla çalışır. **DevKubbe sizin adınıza asla commit ya da push yapmaz** — farkı
  inceler ve push'u kendiniz yaparsınız (Yayın Merkezi'nden ya da kendi Git istemcinizden).

## 🌍 Diller

Arayüz **İngilizce** ve **Türkçe** olarak kullanılabilir. İlk açılışta sistem dilinizi izler; Ayarlar'dan
değiştirebilirsiniz. Sunucu iletileri ve yapay zekâ yanıtları da seçilen dili izler.

<a id="yol-haritasi"></a>

## 🗺️ Platformlar ve yol haritası

- [x] Windows masaüstü uygulaması (kullanıcı başına kurulum, imzalı uygulama içi güncelleme)
- [x] Linux Docker ekip sunucusu (imajlar GHCR'de)
- [x] İngilizce ve Türkçe arayüz
- [x] Deneysel anahtar arkasında Chrome otomasyonu (varsayılan kapalı)
- [ ] Kod imzalı Windows kurulum dosyası
- [ ] macOS masaüstü sürümü — yardımınızı bekliyoruz
- [ ] Linux masaüstü sürümü — yardımınızı bekliyoruz

Her sürümde nelerin değiştiği için [CHANGELOG.md](CHANGELOG.md) dosyasına bakın.

## 🛠️ Geliştirme

Gerekenler: [uv](https://docs.astral.sh/uv/) ile Python 3.13, Node.js 24 ve pnpm 10, Rust (stable).

Tüm kontrolleri (ruff + pytest, tsc + eslint + vitest, cargo check + test, sürüm ve migration denetimleri) tek komutla
çalıştırın:

```powershell
scripts\check.ps1
```

| Yol | İçerik |
|---|---|
| `core/` | Python çekirdeği (`pcc`): API, tarayıcı, kural motoru, işler, veritabanı |
| `apps/desktop/` | React + TypeScript arayüzü ve Tauri (Rust) masaüstü kabuğu |
| `update-server/` | Küçük, ayrı, herkese açık güncelleme sunucusu |
| `scripts/` | Derleme, kontrol ve bakım betikleri |
| `docs/` | Belgeler ve mimari kararlar |
| `profiles/` | Kurulum profili şablonları |

Bu depoda çalışan insanlar ve yapay zekâ kodlama ajanları için kurallar [AGENTS.md](AGENTS.md) dosyasındadır.

## 🤝 Katkı

Katkılarınızı bekliyoruz — [CONTRIBUTING.md](CONTRIBUTING.md) dosyasıyla ve
[ilk katkı için uygun konularla](https://github.com/kubilaytinmaz/DevKubbe-DMT/labels/good%20first%20issue) başlayın.
Her commit'te DCO onayı gerekir (`git commit -s`). Yapay zekâ yardımcısıyla mı çalışıyorsunuz?
[Hazır istem](CONTRIBUTING.md#ai-prompt) var. Lütfen [Davranış Kuralları](CODE_OF_CONDUCT.md)'na uyun; proje
rolleri [GOVERNANCE.md](GOVERNANCE.md) dosyasında anlatılır. Çatal mı açacaksınız? [FORKING.md](FORKING.md) dosyasını
okuyun.

## 💬 Topluluk ve destek

- **Sorular ve fikirler:** [GitHub Discussions](https://github.com/kubilaytinmaz/DevKubbe-DMT/discussions)
- **Hatalar ve özellik istekleri:** [GitHub Issues](https://github.com/kubilaytinmaz/DevKubbe-DMT/issues)
- **Güvenlik açıkları:** [SECURITY.md](SECURITY.md) dosyasında anlatıldığı gibi gizli olarak bildirin — lütfen herkese
  açık issue açmayın.

## 🏛️ Hakkında

DevKubbe, **DMT — Dijitalde Müslümanlar Topluluğu** tarafından geliştirilir; bakımını Kubilay Tınmaz
([@kubilaytinmaz](https://github.com/kubilaytinmaz)) yapar.

## 📄 Lisans

DevKubbe [MIT Lisansı](LICENSE) ile lisanslanmıştır — Telif © DMT — Dijitalde Müslümanlar Topluluğu. Telif ve lisans
notu her kopyada kaldığı sürece serbestçe kullanılabilir, değiştirilebilir ve paylaşılabilir. Bkz. [NOTICE](NOTICE).

**Ticari marka:** "DevKubbe" adı ve logosu MIT lisansının kapsamında **değildir**. Çatallar ve değiştirilmiş sürümler
başka bir ad ve logo kullanmak zorundadır. Bkz. [TRADEMARKS.md](TRADEMARKS.md).

## 🙏 Teşekkürler

DevKubbe pek çok açık kaynak projenin ve tasarım çalışmasının üzerine kuruludur. Lisanslarıyla birlikte tam liste
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) dosyasındadır.

## ⭐ Yıldız geçmişi

<a href="https://star-history.com/#kubilaytinmaz/DevKubbe-DMT&Date">
  <img src="https://api.star-history.com/svg?repos=kubilaytinmaz/DevKubbe-DMT&type=Date" alt="Yıldız geçmişi grafiği" width="600">
</a>
