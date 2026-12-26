<div align="center">

<img src="devkubbe.png" width="120" alt="DevKubbe logosu">

### Kurucular ve geliştiriciler: [Kubilay Tınmaz](https://github.com/kubilaytinmaz) · [Ömer Aktaş](https://github.com/OmerAktas1)

# DevKubbe

**Bütün siteleriniz ve uygulamalarınız için tek, sakin bir kontrol odası — kendi bilgisayarınızda ya da kendi sunucunuzda.**

[![Lisans: MIT](https://img.shields.io/github/license/kubilaytinmaz/DevKubbe-DMT)](LICENSE)
[![Son sürüm](https://img.shields.io/github/v/release/kubilaytinmaz/DevKubbe-DMT?include_prereleases&sort=semver)](https://github.com/kubilaytinmaz/DevKubbe-DMT/releases)
[![CI](https://img.shields.io/github/actions/workflow/status/kubilaytinmaz/DevKubbe-DMT/ci.yml?branch=main&label=CI)](https://github.com/kubilaytinmaz/DevKubbe-DMT/actions/workflows/ci.yml)
[![Katkıya açık](https://img.shields.io/badge/katk%C4%B1ya-a%C3%A7%C4%B1k-2dd4bf)](#katki)

<a href="https://github.com/kubilaytinmaz/DevKubbe-DMT/releases/download/v0.9.8/DevKubbe-Setup-0.9.8.exe"><img src="docs/assets/download-windows.svg" height="56" alt="Download for Windows"></a>
<a href="https://github.com/kubilaytinmaz/DevKubbe-DMT/issues/34"><img src="docs/assets/download-macos.svg" height="56" alt="macOS: in development"></a>

[Ekran görüntüleri](#ekranlar) · [Deneyin](#deneyin) · [Özellikler](#ozellikler) · [Katkı verin](#katki) · [Belgeler](docs/getting-started.md) · [English](README.md)

<img src="docs/assets/tr/map.webp" width="900" alt="DevKubbe ana sayfası: ülkelere göre ziyaretçi haritası, sitelerin tıklama payı ve canlı durum panelleri">

<sub>Görüntülerdeki bütün adlar ve sayılar uydurma örnek veridir.</sub>

</div>

## 👋 Bu nedir?

Birden çok siteye ya da uygulamaya bakıyorsanız bilirsiniz: bir sekmede Search Console, birinde mağaza paneli, birinde
yayına alma ekranı, bir yerde de "iki hafta sonra tekrar bak" notu durur.

DevKubbe hepsini bir araya getirir ve **bugün sizi neyin beklediğini** söyler. Kendi sitelerinizi gezer, seçtiğiniz
kurallara göre denetler, sorunları göreve çevirir, isterseniz düzeltmeyi yapay zekâ yardımcısına hazırlatır ve sonra
**düzeltmenin gerçekten yerine ulaşıp ulaşmadığına yeniden bakar**.

```
TARA → BULGU → GÖREV → DÜZELTME → SİZİN ONAYINIZ → YENİDEN KONTROL → İŞE YARADI MI?
```

Ücretsizdir, açık kaynaktır (MIT) ve **sizin** bilgisayarınızda çalışır. DevKubbe hesabı açılmaz, kullanım verisi toplanmaz.

> **Durum:** beta (0.9.x). Bugün Windows masaüstü uygulaması ve Linux Docker sunucusu var; macOS ve Linux masaüstü sürümleri
> katkı bekliyor.

<a id="ekranlar"></a>

## 📸 Ekran görüntüleri

| | |
|---|---|
| <img src="docs/assets/tr/home.webp" alt="Günlük brifing: sizin işleriniz, uyarılar, push bekleyen depolar ve trafik değişimi"><br>**Günlük brifing.** Sabah açın: sizin işleriniz, bozulan ne var, gönderilmeyi bekleyen ne var. | <img src="docs/assets/tr/traffic.webp" alt="Trafik sayfası: tıklama, gösterim, oran, sıra ve arama motorlarından sitelere akış şeması"><br>**Trafik.** Bütün sitelerin Google ve Bing tıklamaları, önceki dönemle karşılaştırmalı. |
| <img src="docs/assets/tr/findings.webp" alt="Bulgular sayfası: çok kısa başlık gibi sorun kümeleri"><br>**Bulgular.** Sorunlar nedenine göre toplanır; tek değişiklikle kırk sayfa düzelir. | <img src="docs/assets/tr/calendar.webp" alt="Kontrol takvimi: geciken ve bugünkü işler; sizin işleriniz, Claude'un işleri ve ölçümler ayrı"><br>**Kontrol takvimi.** "Buna ayın 15'inde yine bak": sizin işleriniz, yardımcının işleri ve ölçümler ayrı ayrı. |
| <img src="docs/assets/tr/apps.webp" alt="Uygulamalar sayfası: mağaza durumu, dikkat isteyenler ve indirme eğilimi"><br>**Uygulamalar.** Google Play ve App Store yan yana: yorumlar, reddedilen sürümler, indirmeler. | <img src="docs/assets/tr/release.webp" alt="Commit, push ve deploy sayfası: son yayınlar ve bilgisayardan canlı siteye yayın hattı"><br>**Commit & Push & Deploy.** Değişikliğim nerede takıldı: bilgisayarda mı, GitHub'da mı, sunucuda mı? |
| <img src="docs/assets/tr/blog.webp" alt="Blog merkezi: yayın hattı, siteler ve yazı listesi"><br>**Blog merkezi.** Her sitenin taslakları ve yayındaki yazıları, yayın öncesi kontrol listesiyle. | <img src="docs/assets/tr/indexing.webp" alt="İndeksleme sayfası: sitemap'teki sayfalardan dizindeki sayfalara huni"><br>**İndeksleme.** Google hangi sayfaları biliyor, hangilerini dışarıda bırakmış, neden? |

<a id="deneyin"></a>

## 🚀 Deneyin

### 1. Kurun (Windows 10/11)

Kurulum dosyasını [**Releases**](https://github.com/kubilaytinmaz/DevKubbe-DMT/releases/latest) sayfasından indirip
çalıştırın. Yönetici izni gerekmez. İlk açılış ne için kullanacağınızı sorar ve sizi adım adım götürür.

> Kurulum dosyası henüz kod imzalı değil; bu yüzden Windows SmartScreen uyarı gösterir ("Ek bilgi" → "Yine de çalıştır").
> Güncellemeler uygulamanın içinden gelir ve imzalıdır; imzası tutmayan paketi uygulama reddeder.

### 2. Örnek verilerle gezin (site de Rust da gerekmez)

[uv](https://docs.astral.sh/uv/), Node.js 24 ve pnpm 10 yeterli. Aşağıdaki komutlar boş bir klasörü yukarıda gördüğünüz
uydurma sitelerle doldurur ve DevKubbe'yi tarayıcınızda <http://127.0.0.1:1420> adresinde açar:

```powershell
git clone https://github.com/kubilaytinmaz/DevKubbe-DMT.git C:\src\devkubbe
cd C:\src\devkubbe
pnpm install
uv run --project core python scripts/demo_data.py C:\src\devkubbe-demo --lang tr
scripts\dev-web.ps1 -DataDir C:\src\devkubbe-demo
```

### 3. Ekip sunucusu kurun (Docker)

```bash
curl -fsSLO https://raw.githubusercontent.com/kubilaytinmaz/DevKubbe-DMT/main/docker-compose.quickstart.yml
docker compose -f docker-compose.quickstart.yml up -d --wait
docker compose -f docker-compose.quickstart.yml exec devkubbe pcc-core user add admin --role admin
```

Sonra masaüstü uygulamasını **Ayarlar › Sunucu ve ajan** ekranından `http://localhost:8080` adresine bağlayın. Sunucu
anahtarı ilk açılışta veri biriminde oluşur (`secret.key`): verinizden **ayrı** bir yerde yedekleyin, o olmadan saklanan
gizli bilgiler çözülemez. HTTPS arkasındaki gerçek bir sunucu için [docs/self-hosting.md](docs/self-hosting.md) belgesini
izleyin. Komut satırını Türkçe kullanmak için `PCC_LANG=tr` verin.

<a id="ozellikler"></a>

## ✨ Özellikler

| Alan | Neler var |
|---|---|
| 🧭 **Her gün** | Günlük brifing, kontrol takvimi, bildirimler, sitelerinizden gelen mesajlar, ziyaretçi haritası |
| 🔎 **Site sağlığı** | Kendi kurallarınızla (YAML) tarama, bulgular ve görevler, değişiklik takibi, erişilebilirlik ve SSL uyarıları, güvenlik ve yapay zekâ tarayıcısı kontrolleri, görsel denetimi |
| 📈 **Arama** | Google Search Console, Bing ve Yandex: trafik, dizin durumu, sitemap'ler, kontrol grubuyla ölçülen büyüme deneyleri |
| 📝 **İçerik** | Blog merkezi, yayın kontrol listesi, kapak görselleri, seçtiğiniz kaynaklardan konu öneren gündem radarı |
| 🚀 **Yayın** | Depolarınızda bekleyen değişiklikler. Commit ve push'u yalnız *siz* düğmeye basınca yapar; Coolify yayınları izlenir, onayınızla yeniden dağıtılır |
| 📱 **Uygulamalar** | Google Play ve App Store Connect: sürümler, yorumlar, indirmeler, çökme oranları |
| 🖥️ **Terminaller** | Claude Code, Codex, Gemini, OpenCode, Qwen Code, Copilot, Amp, Aider, PowerShell, Git Bash ve WSL için sekmeli, bölünebilir ekran. Yazdıklarınız ve çıktılar kaydedilmez |
| 👥 **Ekip** | İsteğe bağlı sunucu: kullanıcılar, roller (yönetici, düzenleyici, izleyici), proje üyeliği, zorunlu iki adımlı giriş |
| 🛟 **Güvence** | Her hafta deneme amaçlı geri yüklenen otomatik yedekler, tam işlem kaydı |

Planlanan ve bu sürümde kapalı olanlar: IndexNow bildirimi gönderme ve PageSpeed ölçümü.

## 🤝 Güvenebileceğiniz şeyler

- **Tahmin yürütmez.** Ölçülmemiş değer "ölçülmedi" diye görünür; 0 ya da "her şey yolunda" denmez.
- **Karar sizde kalır.** Yapay zekâ oturumları kısıtlı araçlarla çalışır, commit ve push yapmalarına izin verilmez. Proje
  eklemek klasöre hiçbir şey yazmaz. Commit ve push yalnız siz düğmeye basınca olur.
- **Nazik bir ziyaretçidir.** Yalnız eklediğiniz siteleri gezer: sunucu başına aynı anda en çok **2 istek**, istekler arasında
  en az **1 saniye**; tarayıcı `robots.txt`'e uyar ve kendini tanıtır. Zamanlanmış tam taramalar gece çalışır; yeni eklenen
  sitenin ilk taraması ve sizin başlattıklarınız hemen başlar. İstisnalar (haftalık küçük güvenlik kontrolü ve yapay zekâ
  tarayıcısı denemesi) [güvenlik modelinde](docs/security-model.md#crawler-politeness) yazılıdır.
- **Veriniz sizde kalır.** Gizli bilgiler şifrelenir (Windows DPAPI ya da AES-256-GCM). DevKubbe'nin kendiliğinden bağlandığı
  adresler [Network connections](docs/security-model.md#network-connections) bölümünde listelidir.

<a id="katki"></a>

## 💚 Birlikte geliştirelim

DevKubbe küçük bir ekibin kendi aracı olarak başladı. Bir ekibin tek başına yapabileceğinden daha iyi olsun diye herkese
açtık. **Uzman olmanız da kod yazmanız da gerekmez.** Bir yazım hatası, anlaşılmayan bir cümle ya da iyi bir soru da
katkıdır. Türkçe ve İngilizce yazabilirsiniz.

| Şunu yapmak istiyorum… | Buradan başlayın |
|---|---|
| 🌱 küçük bir ilk katkı | [İlk katkıya uygun konular](https://github.com/kubilaytinmaz/DevKubbe-DMT/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22) |
| 🐞 çalışmayan bir şeyi bildirmek | [Hata bildirimi](https://github.com/kubilaytinmaz/DevKubbe-DMT/issues/new?template=bug_report.yml) |
| 💡 fikir önermek | [Özellik isteği](https://github.com/kubilaytinmaz/DevKubbe-DMT/issues/new?template=feature_request.yml) ya da [Discussions](https://github.com/kubilaytinmaz/DevKubbe-DMT/discussions) |
| 🌍 çeviriyi ya da belgeleri iyileştirmek | [Çeviriler](CONTRIBUTING.md#translations) |
| 🍎 🐧 masaüstü uygulamasını macOS'a ya da Linux'a taşımak | [macOS sürümü](https://github.com/kubilaytinmaz/DevKubbe-DMT/issues/34) · [Linux sürümü](https://github.com/kubilaytinmaz/DevKubbe-DMT/issues/35) |
| 🧩 kural, hosting paneli ya da blog biçimi eklemek | [DevKubbe'yi genişletmek](docs/extending.md) — her biri için kısa tarif |
| 🤖 yapay zekâ yardımcısıyla katkı vermek | Claude Code, Codex ya da Gemini'ye yapıştırılacak [hazır istem](CONTRIBUTING.md#ai-prompt) |

**İlk katkınıza kısa yol**

1. Örnek verili DevKubbe'yi açın ([Deneyin, 2. adım](#deneyin)) ve daha iyi olmasını istediğiniz bir şey bulun.
2. İlgili konuya bir selam yazın ya da yeni konu açın; böylece aynı işi iki kişi yapmaz.
3. Depoyu çatallayın, dal açın, değiştirin, `scripts\check.ps1` çalıştırın. Aynı denetimler GitHub'da da çalışır.
4. Commit'i onay satırıyla atın (`git commit -s`) ve pull request açın. Biz inceleriz, sorularınızı seve seve yanıtlarız.

Ayrıntı: [CONTRIBUTING.md](CONTRIBUTING.md) · [Davranış kuralları](CODE_OF_CONDUCT.md) · [Yönetim](GOVERNANCE.md)

## 🧱 Nasıl kuruldu?

| Yol | İçinde ne var |
|---|---|
| `core/` | Python 3.13: API (FastAPI), tarayıcı, kural motoru, işler, SQLite veritabanı |
| `apps/desktop/` | React + TypeScript arayüzü ve Tauri (Rust) masaüstü kabuğu |
| `update-server/` | Kendi güncelleme kanalınız için isteğe bağlı küçük sunucu |
| `scripts/` | Derleme, denetim ve bakım betikleri, örnek veri |
| `docs/` | Belgeler ve mimari kararlar (İngilizce) |
| `profiles/` | Kurulum profili örnekleri |

Parçaların birlikte nasıl çalıştığı [mimari belgesinde](docs/architecture.md) anlatılır. Kod üzerinde çalışan insanların ve
yapay zekâ yardımcılarının uyduğu kurallar [AGENTS.md](AGENTS.md) dosyasındadır.

## 📚 Belgeler

[Başlangıç](docs/getting-started.md) · [Masaüstü uygulaması](docs/desktop.md) · [Kendi sunucunuz](docs/self-hosting.md) ·
[Bağlantılar](docs/integrations/README.md) · [Yapay zekâ yardımcıları](docs/integrations/ai-assistants.md) ·
[Terminaller](docs/terminals.md) · [Takvim dosyaları](docs/calendar-files.md) · [Mimari](docs/architecture.md) ·
[Genişletme](docs/extending.md) · [Güvenlik modeli](docs/security-model.md) · [Güncelleme sunucusu](docs/update-server.md) ·
[Sürüm notları](CHANGELOG.md)

Belgeler İngilizcedir; Türkçeye çevirmek isterseniz bir konu açmanız yeterli.

## 🤖 Yapay zekâ ve deneysel bölümler

- DevKubbe yapay zekâ modeli içermez, anahtar tutmaz. [Claude Code](https://docs.claude.com/en/docs/claude-code) gibi, sizin
  kurup giriş yaptığınız araçları başlatır; yerel [Ollama](https://ollama.com/) modeli isteğe bağlıdır. Yapay zekâ işleri siz
  düğmeye basınca ya da bir otomasyonu açınca başlar.
- Google, Search Console ve Play Console'daki birkaç işlem için API sunmuyor. DevKubbe bunları bir Chrome penceresiyle
  yapabilir, ama bu Google'ın koşullarına aykırı olabilir. Bu yüzden **başta kapalıdır** (**Ayarlar › Genel › Deneysel
  özellikler**); açmak sizin sorumluluğunuzdadır.

## 🗺️ Yol haritası

- [x] İmzalı uygulama içi güncellemeyle Windows masaüstü uygulaması
- [x] Linux Docker sunucusu, imajlar GHCR'de
- [x] İngilizce ve Türkçe arayüz
- [ ] Kod imzalı Windows kurulum dosyası
- [ ] macOS masaüstü sürümü — [yardım bekliyor](https://github.com/kubilaytinmaz/DevKubbe-DMT/issues/34)
- [ ] Linux masaüstü sürümü — [yardım bekliyor](https://github.com/kubilaytinmaz/DevKubbe-DMT/issues/35)

## 💬 Sorular ve güvenlik

Sorular ve fikirler: [Discussions](https://github.com/kubilaytinmaz/DevKubbe-DMT/discussions). Hatalar:
[Issues](https://github.com/kubilaytinmaz/DevKubbe-DMT/issues). Güvenlik açığını lütfen herkese açık konu açmadan,
[SECURITY.md](SECURITY.md) dosyasındaki gibi **gizli** bildirin.

## 📄 Lisans ve ad

[MIT](LICENSE) — Telif hakkı © DMT — Dijitalde Müslümanlar Topluluğu ve katkı verenler. Telif ve lisans bildirimi her kopyada
durduğu sürece kullanabilir, değiştirebilir ve paylaşabilirsiniz. DevKubbe'yi DMT geliştirir; bakımını Kubilay Tınmaz
([@kubilaytinmaz](https://github.com/kubilaytinmaz)) yapar.

"DevKubbe" adı ve logosu MIT lisansına dahil değildir: çatallar ve değiştirilmiş sürümler kendi adını ve logosunu kullanır
([TRADEMARKS.md](TRADEMARKS.md), [FORKING.md](FORKING.md)). DevKubbe birçok açık kaynak projenin omuzlarında yükselir;
liste [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) dosyasında. Teşekkürler!

<div align="center">

**DevKubbe işinize yaradıysa bir ⭐ başkalarının da bulmasını sağlar.**

</div>
