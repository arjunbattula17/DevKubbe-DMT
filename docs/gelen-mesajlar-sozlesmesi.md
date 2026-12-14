# Gelen Mesajlar sözleşmesi (sürüm 1, Faz 59)

DevKubbe, projelerin sitelerindeki iletişim ve talep formlarından gelen kayıtları tek sayfada gösterir.
Her site aşağıdaki **salt-okunur** adresi sunar; DevKubbe bu adresi düzenli aralıkla (10 dakika) çeker
ve kayıtları kendi veritabanında saklar. Site tarafında hiçbir şey değiştirilmez (okundu bilgisi vb.
yalnız DevKubbe'de tutulur).

## Adres

```
GET https://<site>/api/devkubbe/inbox?since=<ISO-8601>&limit=<1..500>
Authorization: Bearer <DEVKUBBE_INBOX_TOKEN>
```

- Varsayılan yol `/api/devkubbe/inbox`. API ayrı bir alan adındaysa (ör. `api.<site>`) ya da yol
  verilemiyorsa DevKubbe'de proje başına tam adres girilebilir.
- `since` (isteğe bağlı): bu ana **eşit veya sonra** oluşturulan kayıtlar (`created_at >= since`).
  Yoksa en eski kayıttan başlanır.
- `limit` (isteğe bağlı): varsayılan 200, en çok 500 (büyüğü 500'e indirilir).
- Sıralama: `created_at` artan, eşitlikte `id` artan.

## Kimlik doğrulama ve güvenlik (site tarafında zorunlu)

- Anahtar sitenin ortam değişkeni `DEVKUBBE_INBOX_TOKEN`'dan okunur. Tanımlı değilse ya da 32
  karakterden kısaysa adres **404** döner (özellik kapalı; varlığı belli olmaz).
- `Authorization: Bearer <anahtar>` sabit zamanlı karşılaştırılır (`crypto.timingSafeEqual`,
  `hash_equals`). Yanlış/eksik anahtar: **401** `{"error":"unauthorized"}`.
- Yalnız GET. Yanıtta `Cache-Control: no-store`, `X-Robots-Tag: noindex`; CORS başlığı verilmez.
- Adres sitenin oturum/yönetici ara katmanına, dil yönlendirmesine (`/[locale]`), önbelleğine ya da
  statik üretimine takılmamalı (Next.js: `export const dynamic = "force-dynamic"`).
- Anahtar loga yazılmaz. Pasaport/kimlik bilgisi, ödeme bilgisi, parola, IP adresi döndürülmez.

## Yanıt (200, `application/json; charset=utf-8`)

```json
{
  "version": 1,
  "site": "ornekseyahat",
  "items": [
    {
      "id": "iletisim:3f2a…",
      "kind": "iletisim",
      "form": "İletişim formu",
      "name": "Ahmet Y.",
      "email": "ahmet@example.com",
      "phone": "+90 555 000 00 00",
      "subject": "Umre fiyatları",
      "message": "Merhaba, …",
      "page": "/iletisim",
      "created_at": "2026-11-05T09:30:00.000Z",
      "site_status": "okundu",
      "extra": {"Kişi sayısı": "4", "Tercih edilen ay": "Ocak"}
    }
  ],
  "has_more": false
}
```

| Alan | Zorunlu | Açıklama |
|---|---|---|
| `id` | evet | Sitede tekil, kalıcı; en çok 100 karakter. Birden çok tablo varsa önek kullanılır (`iletisim:`, `talep:`). |
| `kind` | evet | `iletisim` · `talep` (teklif/tur talebi/geri arama/rezervasyon isteği) · `basvuru` (firma/kurye/iş başvurusu) · `kurban` · `bildirim` (şikâyet/sorun bildirimi) · `diger` |
| `form` | hayır | Formun Türkçe kısa adı ("Tur teklif formu"). |
| `name`, `email`, `phone`, `subject`, `message` | hayır | Boş olanlar `null` ya da hiç yazılmaz. |
| `page` | hayır | Formun gönderildiği sayfa yolu. |
| `created_at` | evet | ISO-8601, saat dilimli (UTC `Z` önerilir). |
| `site_status` | hayır | Sitenin kendi durumu, serbest metin (bilgi amaçlı). |
| `extra` | hayır | Düz `{metin: metin}` sözlüğü, en çok 20 anahtar; formun diğer alanları (Türkçe etiketlerle). |

- `has_more`: aynı sorguda `limit`'ten fazla kayıt varsa `true`. DevKubbe bir sonraki istekte son
  kaydın `created_at` değerini `since` olarak gönderir ve tekrar eden `id`'leri atlar.
- Test kayıtları (`is_test` vb.) ve silinmiş (`deleted_at` dolu) kayıtlar döndürülmez.

## DevKubbe tarafı

- Anahtar DevKubbe'de "Gelen Mesajlar → Bağlantılar → Bağla" ile üretilir (tarayıcıda, rastgele 48
  karakter); kullanıcı aynı değeri sitenin Coolify ortam değişkenine (`DEVKUBBE_INBOX_TOKEN`) yazar.
  DevKubbe anahtarı yalnız `pcc.credentials` ile saklar (`inbox:<slug>`), API'den geri döndürmez.
- Alan uzunlukları DevKubbe'de kırpılır (ad 200, e-posta 320, telefon 60, konu 300, mesaj 20.000);
  geçersiz kayıt atlanır ve sayılır. Siteden kaybolan kayıt DevKubbe'de silinmez.
