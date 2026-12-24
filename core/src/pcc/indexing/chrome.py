# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Search Console "Dizine eklenmesini iste" düğmesini Chrome DevTools Protokolü (CDP) ile kullanır.

gsc-panel/gsc_tarayici.py'nin taşınmış hâli. Google bu işlemi API ile vermiyor (Indexing API normal sayfalarda
istekleri kabul edip işlemiyor, 2026-10-11'de denendi). Kullanıcı kararıyla (15.10) gsc-panel'in girişli Chrome
profili ve portu (9333) kullanılır; ikisi aynı anda çalıştırılmaz. Yalnızca 127.0.0.1.

Kota Google hesabı başına ~10/gün (kayan 24 saat gibi davranıyor): "Kota aşıldı" gelince durur. Art arda 3 hata
(Search Console arayüzü değişmiş olabilir) ya da hedef sayıya ulaşınca da durur.
"""

from __future__ import annotations

import contextlib
import itertools
import json
import logging
import os
import subprocess
import sys
import time
import urllib.request
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import quote

log = logging.getLogger("pcc.chrome")

ACCOUNTS = (0, 1, 2, 3)
RESULTS = ("gonderildi", "dizinde", "kota", "reddedildi", "hata", "yetki")


class ChromeError(RuntimeError):
    pass


class NotLoggedIn(ChromeError):
    pass


OnResult = Callable[[str, str, str, str | None], None]


class IndexRequester(Protocol):
    def request(self, items: list[tuple[str, str]], on_result: OnResult, *, target: int,
                accounts: dict[str, int], stop: Callable[[], bool]) -> dict[str, int]:
        """items: sıralı [(mülk, url)]. Her adres için on_result(mülk, url, sonuç, mesaj). Öğrenilen mülk → /u/N
        hesap numaralarını döner."""
        ...

    def read_reports(self, props: list[str], accounts: dict[str, int],
                     on_result: Callable[[str, dict[str, Any]], None],
                     stop: Callable[[], bool]) -> dict[str, int]:
        """Her mülk için "Sayfa dizine ekleme" raporunu okur (Faz 34); hiçbir şeye tıklamaz. props: sıralı mülk
        listesi. Her mülk için on_result(mülk, sonuç) — sonuç read_report_one ile aynı biçimde. Öğrenilen mülk →
        /u/N hesap numaralarını döner."""
        ...  # pragma: no cover - Protocol

    def read_reason(self, prop: str, reason_tr: str, item_key: str | None, account: int,
                    examples_max: int) -> dict[str, Any]:
        """Bir nedenin ayrıntı (drilldown) sayfasını okur (Faz 35): ilk tespit tarihi, doğrulama durumu,
        etkilenen sayfa sayısı ve en fazla `examples_max` örnek adres. `item_key` biliniyorsa doğrudan oraya
        gidilir; yoksa özet sayfasında nedenin satırına tıklanır (sayfa içi gezinme, Search Console'da hiçbir
        şeyi değiştirmez) ve adresten öğrenilir. Hiçbir düğmeye tıklamaz."""
        ...

    def read_reasons(self, items: list[tuple[Any, str, str, str | None, int]], examples_max: int,
                     on_result: Callable[[Any, dict[str, Any]], None], stop: Callable[[], bool]) -> None:
        """`read_reason`'ın toplu hâli: items = [(anahtar, mülk, neden, item_key, hesap)], hepsi tek Chrome
        oturumunda okunur; her biri için on_result(anahtar, sonuç)."""
        ...

    def validate_fix(self, prop: str, item_key: str | None, account: int,
                     reason_tr: str | None = None) -> dict[str, Any]:
        """Nedenin ayrıntı sayfasındaki "Düzeltmeyi doğrula" düğmesine TEK KEZ tıklar (Faz 35, yalnız onaylı
        işlemde çağrılır). item_key None ise rapordaki `reason_tr` satırından bulunur ve sonuçta döner. Dönen
        sözlük {'durum': 'tamam'|'zaten_suruyor'|'desteklenmiyor'|'hata'|'yetki', 'mesaj'?, 'item_key'?}."""
        ...


# --- sayfa betikleri (Türkçe ve İngilizce arayüz) -------------------------------------------------------------
NO_ACCESS = r"/erişiminiz yok|izniniz yok|don't have access|do not have access|not have permission/i"
BOX_JS = r"""
(() => {
  const metin = document.body ? document.body.innerText : "";
  if (/welcome/i.test(location.pathname) || __NO_ACCESS__.test(metin)) return "yetki";
  const k = [...document.querySelectorAll("input[type=text]")].find((i) => {
    const a = i.getAttribute("aria-label") || "";
    return /URL/.test(a) && /incele|inspect/i.test(a);
  });
  if (!k) return null;
  k.focus(); k.value = "";
  return "tamam";
})()
""".replace("__NO_ACCESS__", NO_ACCESS)
RESULT_JS = r"""
((url) => {
  if (!location.pathname.includes("/inspect")) return null;
  const m = document.body.innerText;
  if (!m.includes(url)) return null;
  const ISTE = ["DİZİNE EKLENMESİNİ İSTE", "REQUEST INDEXING"];
  const dugme = [...document.querySelectorAll("[role=button]")]
    .some((e) => ISTE.includes(e.innerText.trim().toLocaleUpperCase("tr")));
  if (/URL Google'da yok|URL is not on Google/i.test(m)) return { dizinde: false, dugme };
  if (/URL Google'da|URL is on Google/i.test(m)) return { dizinde: true, dugme };
  return null;
})(__URL__)
"""
CLICK_JS = r"""
(() => {
  const ISTE = ["DİZİNE EKLENMESİNİ İSTE", "REQUEST INDEXING"];
  const b = [...document.querySelectorAll("[role=button]")]
    .find((e) => ISTE.includes(e.innerText.trim().toLocaleUpperCase("tr")));
  if (!b) return false;
  b.click();
  return true;
})()
"""
DIALOG_JS = r"""
(() => {
  const t = [...document.querySelectorAll("[role=dialog],[role=alertdialog]")].map((d) => d.innerText).join("\n");
  if (/Dizine eklenmesi istendi|Indexing requested/i.test(t)) return { durum: "gonderildi" };
  if (/Kota aşıldı|Quota exceeded/i.test(t)) return { durum: "kota" };
  if (/reddedildi|rejected/i.test(t)) return { durum: "reddedildi", mesaj: "Google isteği reddetti" };
  // "Bir sorun oluştu" günlük hak bittiğinde çıkıyor (2026-11-16 ölçümü); "Kota aşıldı" iletisinden ayrı ama
  // aynı anlama geliyor — "hata" sayılırsa adres 3 gün yanlışlıkla cezalandırılır (bkz. google_candidates).
  const h = t.match(/[^\n]*(Bir sorun oluştu|Something went wrong)[^\n]*/i);
  return h ? { durum: "kota", mesaj: h[0].trim().slice(0, 200) } : null;
})()
"""

# --- "Sayfa dizine ekleme" raporunu oku (Faz 34) --------------------------------------------------------------
# gsc-panel/gsc_tarayici.py'nin taşınmış hâli: yalnız sayfa okur, hiçbir şeye tıklamaz ya da yazmaz.
REPORT_JS = r"""
(async () => {
  const bekle = (ms) => new Promise((r) => setTimeout(r, ms));
  const sayi = (s) => {
    const n = parseInt(String(s ?? "").replace(/[^\d]/g, ""), 10);
    return Number.isFinite(n) ? n : null;
  };
  const ETIKET = { indekste: ["Dizine eklenen", "Indexed"], disinda: ["Dizine eklenmedi", "Not indexed"] };
  const deger = (adlar) => {
    for (const e of document.querySelectorAll("[title]")) {
      if (!adlar.includes(e.getAttribute("title"))) continue;
      const v = e.nextElementSibling;
      const n = v && sayi(v.getAttribute("title"));
      if (n != null) return n;
    }
    return null;
  };
  for (let i = 0; i < 60; i++) {
    if (location.host.startsWith("accounts.")) return { hata: "giris" };
    if (deger(ETIKET.indekste) != null && deger(ETIKET.disinda) != null) break;
    const metin = document.body ? document.body.innerText : "";
    const yetkisiz = /erişiminiz yok|izniniz yok|don't have access|do not have access|not have permission/i;
    if (/welcome/i.test(location.pathname) || yetkisiz.test(metin)) return { hata: "yetki" };
    await bekle(500);
  }
  const indekste = deger(ETIKET.indekste), disinda = deger(ETIKET.disinda);
  if (indekste == null || disinda == null) return { hata: "okunamadi" };

  const metin = document.body.innerText;
  const guncelleme = (metin.match(/(?:Son güncelleme|Last updated?)\s*:?\s*([^\n]+)/i) || [])[1] || null;
  const nedenler = [];
  const satirlar = metin.split("\n");
  for (let i = 0; i < satirlar.length; i++) {
    const m = satirlar[i].match(/^(.+?)\t(Web sitesi|Google sistemleri|Website|Google systems)\t/);
    if (!m) continue;
    for (let j = i + 1; j < Math.min(i + 6, satirlar.length); j++) {
      const s = satirlar[j].trim();
      if (/^[\d.,]+$/.test(s)) { nedenler.push({ neden: m[1].trim(), kaynak: m[2], adet: sayi(s) }); break; }
    }
  }

  // Gömülü grafik verisi: [zaman_ms, [dizine_eklenmeyen, dizine_eklenen, gösterim]]. Son noktası özetle
  // eşleşen seri seçilir (sırası tersse düzeltilir).
  let gecmis = [];
  for (const sc of document.querySelectorAll("script")) {
    const t = sc.textContent;
    if (!t.includes("AF_initDataCallback")) continue;
    let seri = [...t.matchAll(/\[(\d{13}),\[(\d+),(\d+)/g)].map((m) => [Number(m[1]), Number(m[2]), Number(m[3])]);
    if (!seri.length) continue;
    const son = seri[seri.length - 1];
    if (son[1] === indekste && son[2] === disinda) seri = seri.map(([z, a, b]) => [z, b, a]);
    else if (!(son[1] === disinda && son[2] === indekste)) continue;
    if (seri.length > gecmis.length) gecmis = seri;
  }
  return {
    indekste, disinda, guncelleme, nedenler,
    gecmis: gecmis.map(([z, d, x]) => ({ tarih: new Date(z).toISOString().slice(0, 10), disinda: d, indekste: x })),
  };
})()
"""


def report_url(prop: str, account: int) -> str:
    return f"https://search.google.com/u/{account}/search-console/index?resource_id={quote(prop, safe='')}"


def report_date(text: str | None) -> str | None:
    """'21.09.2026' → '2026-09-21' (tanınmazsa None)."""
    if not text:
        return None
    parts = text.strip().split(".")
    if len(parts) != 3:
        return None
    try:
        return date(int(parts[2][:4]), int(parts[1]), int(parts[0])).isoformat()
    except ValueError:
        return None


def read_report_one(t: Cdp, session: str, prop: str, accounts: list[int]) -> dict[str, Any]:
    """Tek mülk için "Sayfa dizine ekleme" raporunu okur; hesapları sırayla dener (gsc-panel `_site_oku`).
    Dönen sözlük {'indekste', 'disinda', 'guncelleme', 'nedenler', 'gecmis', 'hesap'} ya da {'hata': ...}."""
    for account in accounts:
        t.cmd("Page.navigate", {"url": report_url(prop, account)}, session)
        _wait_load(t, session, quote(prop, safe=""))
        res = t.cmd("Runtime.evaluate", {"expression": REPORT_JS, "awaitPromise": True, "returnByValue": True},
                    session, timeout=60)
        value = res.get("result", {}).get("value") or {"hata": "okunamadi"}
        if value.get("hata") == "giris":
            raise NotLoggedIn("DevKubbe'nin Chrome profilinde Google hesabına giriş yapılmamış")
        if value.get("hata") == "yetki":
            continue  # bu hesapta mülk yok; sıradaki hesabı dene
        value["hesap"] = account
        return value
    return {"hata": "yetki"}


def drilldown_url(prop: str, item_key: str, account: int) -> str:
    return (f"https://search.google.com/u/{account}/search-console/index/drilldown?"
            f"resource_id={quote(prop, safe='')}&item_key={quote(item_key, safe='')}")


# --- Neden ayrıntısı (drilldown): ilk tespit, doğrulama durumu, örnek adresler (Faz 35) -------------------
# Yalnız sayfa okur ve "Sonraki sayfa" düğmesiyle gezinir; "Düzeltmeyi doğrula" düğmesine dokunmaz.
DRILLDOWN_JS = r"""
(async () => {
  const bekle = (ms) => new Promise((r) => setTimeout(r, ms));
  const sayi = (s) => {
    const n = parseInt(String(s ?? "").replace(/[^\d]/g, ""), 10);
    return Number.isFinite(n) ? n : null;
  };
  for (let i = 0; i < 60; i++) {
    if (location.host.startsWith("accounts.")) return { hata: "giris" };
    const metin0 = document.body ? document.body.innerText : "";
    const yetkisiz = /erişiminiz yok|izniniz yok|don't have access|do not have access|not have permission/i;
    if (/welcome/i.test(location.pathname) || yetkisiz.test(metin0)) return { hata: "yetki" };
    if (/ilk tespit tarihi|first detected/i.test(metin0)) break;
    await bekle(500);
  }
  const metin = document.body.innerText;
  const ilkTespit = (metin.match(/(?:İlk tespit tarihi|First detected)\s*:?\s*([^\n]+)/i) || [])[1] || null;
  const dogrulamaMetni = (metin.match(/(?:Doğrulama durumu|Validation status)\s*:?\s*([^\n]+)/i) || [])[1] || null;
  const etkilenen = sayi((metin.match(/(?:Etkilenen sayfa sayısı|Affected pages?)\s*:?\s*([\d.,]+)/i) || [])[1]);

  // Örnekler tablosu: innerText'te URL ve tarih hücreleri arasındaki ayraç (tab/boşluk/satır sonu) Google'ın
  // sürümüne göre değişiyor; metin ayrıştırmak yerine doğrudan satır/hücre elemanlarından okunur (2026-10-20'de
  // bu nedenle hiçbir nedende örnek adres hiç yakalanamadığı fark edildi — bkz. faz-39 raporu).
  const ornekler = [];
  const satirlar = [...document.querySelectorAll("[role=row], tr")];
  for (const satir of satirlar) {
    const hucreler = [...satir.querySelectorAll("[role=gridcell], [role=cell], td, th")]
      // Adres hücresindeki simge düğmeleri (Material yazı tipi glifleri, Unicode özel alan) innerText'e karışıyor:
      // 2026-12-17'de 7.307 örnek adresin 6.839'unun sonunda U+E14D U+E89E U+E8B6 vardı.
      .map((h) => (h.innerText || "").replace(/[\uE000-\uF8FF]/g, "").trim())
      .filter(Boolean);
    const url = hucreler.find((h) => /^https?:\/\//.test(h));
    if (!url) continue;
    const tarih = hucreler.find((h) => h !== url) || null;
    ornekler.push({ url, son_tarama: tarih });
  }
  const sonrakiVar = [...document.querySelectorAll("button, [role=button]")].some(
    (b) => /^(sonraki sayfa|next page)$/i.test((b.getAttribute("aria-label") || "").trim())
      && !b.disabled && b.getAttribute("aria-disabled") !== "true");
  return { ilk_tespit: ilkTespit, dogrulama_metni: dogrulamaMetni, etkilenen, ornekler, sonraki_var: sonrakiVar,
          url: location.href };
})()
"""

NEXT_PAGE_JS = r"""
(() => {
  const b = [...document.querySelectorAll("button, [role=button]")].find(
    (b) => /^(sonraki sayfa|next page)$/i.test((b.getAttribute("aria-label") || "").trim()));
  if (!b || b.disabled || b.getAttribute("aria-disabled") === "true") return false;
  b.click();
  return true;
})()
"""

# Özet sayfasında nedenin satırına tıklayıp ayrıntı sayfasına geçer (sayfa içi gezinme; hiçbir şeyi değiştirmez).
CLICK_REASON_ROW_JS = r"""
(() => {
  const hedef = __REASON__;
  const satir = [...document.querySelectorAll("[role=row], tr")].find((r) => {
    const tx = (r.innerText || "").replace(/\s+/g, " ").trim();
    return tx.startsWith(hedef);
  });
  if (!satir) return false;
  satir.click();
  return true;
})()
"""

# Search Console düğmeyi CSS ile büyük harfe çevirir; Türkçe arayüzde innerText "DÜZELTMEYİ DOĞRULA" döner ve
# "İ" harfi JS'in /i bayrağıyla "i"ye eşlenmez — düğme hiç bulunamıyor, her neden "desteklenmiyor" düşüyordu
# (2026-10-20, bir sitede: 10 nedenin hepsinde düğme vardı). Bu yüzden textContent + Türkçe küçük harf.
_VALIDATE_BUTTON_JS = r"""
  const kucuk = (s) => String(s || "").toLocaleLowerCase("tr-TR").replace(/\s+/g, " ").trim();
  const dugme = [...document.querySelectorAll("button, [role=button]")].find((b) => /düzeltmeyi doğrula|validate fix/
    .test(kucuk(b.textContent) + " " + kucuk(b.innerText) + " " + kucuk(b.getAttribute("aria-label"))));
"""

VALIDATION_STATE_JS = r"""
(() => {
  const metin = document.body.innerText;
  const dogrulamaMetni = (metin.match(/(?:Doğrulama durumu|Validation status)\s*:?\s*([^\n]+)/i) || [])[1] || null;
  __BUTTON__
  const etkin = !!dugme && !dugme.disabled && dugme.getAttribute("aria-disabled") !== "true";
  return { dogrulama_metni: dogrulamaMetni, dugme_var: !!dugme, dugme_etkin: etkin };
})()
""".replace("__BUTTON__", _VALIDATE_BUTTON_JS)

VALIDATE_CLICK_JS = r"""
(() => {
  __BUTTON__
  if (!dugme || dugme.disabled || dugme.getAttribute("aria-disabled") === "true") return false;
  dugme.click();
  return true;
})()
""".replace("__BUTTON__", _VALIDATE_BUTTON_JS)

# Sayfa gövdesi tıklamadan önce zaten "başlatıldı/started" içeriyorsa (__BODY__ = false) yalnız iletişim
# kutularına bakılır; yoksa sayfadaki eski bir metin tıklama "başarılı" diye okunurdu.
VALIDATE_RESULT_JS = r"""
(() => {
  const kucuk = (s) => String(s || "").toLocaleLowerCase("tr-TR");
  const kutular = [...document.querySelectorAll("[role=dialog],[role=alertdialog],[role=alert],[role=status]")]
    .map((d) => d.innerText).join("\n");
  const t = kucuk(kutular + (__BODY__ ? "\n" + document.body.innerText : ""));
  if (/başlatıldı|başladı|started/.test(t)) return { durum: "tamam" };
  const h = (kutular + "\n" + document.body.innerText).match(/[^\n]*(Bir sorun oluştu|Something went wrong)[^\n]*/i);
  return h ? { durum: "hata", mesaj: h[0].trim().slice(0, 200) } : null;
})()
"""

BODY_STARTED_JS = r"""/başlatıldı|başladı|started/.test(document.body.innerText.toLocaleLowerCase("tr-TR"))"""


def validation_state_from_text(text: str | None) -> str:
    if not text:
        return "bilinmiyor"
    t = text.lower()
    if ("başla" in t and ("madı" in t or "ma yapılmadı" in t)) or "not started" in t:
        return "baslamadi"
    if ("başarı" in t and ("sız" in t or "siz" in t)) or "failed" in t:
        return "basarisiz"
    if "başarılı" in t or "passed" in t or "fixed" in t:
        return "basarili"
    if "başla" in t or "started" in t or "progress" in t:
        return "basladi"
    return "bilinmiyor"


def read_reason_one(t: Cdp, session: str, prop: str, reason_tr: str, item_key: str | None, account: int,
                    examples_max: int) -> dict[str, Any]:
    """Tek nedenin ayrıntısını okur (Faz 35); yalnız sayfa okur ve gezinir, hiçbir şeye tıklamaz."""
    if item_key:
        t.cmd("Page.navigate", {"url": drilldown_url(prop, item_key, account)}, session)
        _wait_load(t, session, "drilldown")
    else:
        t.cmd("Page.navigate", {"url": report_url(prop, account)}, session)
        _wait_load(t, session, quote(prop, safe=""))
        clicked = _poll(lambda: t.js(session, CLICK_REASON_ROW_JS.replace("__REASON__", json.dumps(reason_tr))),
                        20, 1.0)
        if not clicked:
            return {"hata": "satir_bulunamadi"}
        _wait_load(t, session, "drilldown")
    url = str(t.js(session, "location.href") or "")
    learned_key = None
    if "item_key=" in url:
        learned_key = url.split("item_key=", 1)[1].split("&", 1)[0]
        from urllib.parse import unquote
        learned_key = unquote(learned_key)
    examples: list[dict[str, Any]] = []
    for _page in range(1 + examples_max // 100):
        res = t.cmd("Runtime.evaluate", {"expression": DRILLDOWN_JS, "awaitPromise": True, "returnByValue": True},
                    session, timeout=60)
        value = res.get("result", {}).get("value") or {"hata": "okunamadi"}
        if value.get("hata") == "giris":
            raise NotLoggedIn("DevKubbe'nin Chrome profilinde Google hesabına giriş yapılmamış")
        if value.get("hata"):
            return {**value, "item_key": learned_key, "hesap": account}
        for row in value.get("ornekler") or []:
            if len(examples) >= examples_max:
                break
            examples.append(row)
        if len(examples) >= examples_max or not value.get("sonraki_var"):
            value["ornekler"] = examples
            value["item_key"] = learned_key
            value["hesap"] = account
            return value
        if not t.js(session, NEXT_PAGE_JS):
            value["ornekler"] = examples
            value["item_key"] = learned_key
            value["hesap"] = account
            return value
        time.sleep(1.0)
    return {"ilk_tespit": None, "dogrulama_metni": None, "etkilenen": None, "ornekler": examples,
           "item_key": learned_key, "hesap": account}


def validate_fix_one(t: Cdp, session: str, prop: str, item_key: str | None, account: int,
                     reason_tr: str | None = None) -> dict[str, Any]:
    """"Düzeltmeyi doğrula" düğmesine tek kez tıklar (Faz 35); yalnız onaylı işlemde çağrılır. item_key
    bilinmiyorsa (rapor okunurken öğrenilememişse) rapordaki neden satırına gezinilip öğrenilir ve sonuçta
    `item_key` olarak döner — yoksa bu nedenler hiç Chrome'a gitmeden "desteklenmiyor" düşüyordu."""
    if item_key:
        t.cmd("Page.navigate", {"url": drilldown_url(prop, item_key, account)}, session)
        _wait_load(t, session, "drilldown")
    else:
        if not reason_tr:
            return {"durum": "desteklenmiyor", "mesaj": "Bu neden için Search Console item_key bilinmiyor"}
        t.cmd("Page.navigate", {"url": report_url(prop, account)}, session)
        _wait_load(t, session, quote(prop, safe=""))
        clicked = _poll(lambda: t.js(session, CLICK_REASON_ROW_JS.replace("__REASON__", json.dumps(reason_tr))),
                        20, 1.0)
        if not clicked:
            return {"durum": "desteklenmiyor", "mesaj": "Neden Search Console raporunda bulunamadı"}
        _wait_load(t, session, "drilldown")
        url = str(t.js(session, "location.href") or "")
        if "item_key=" in url:
            from urllib.parse import unquote
            item_key = unquote(url.split("item_key=", 1)[1].split("&", 1)[0])
    out = _validate_on_drilldown(t, session)
    return {**out, "item_key": item_key} if item_key else out


def _validate_on_drilldown(t: Cdp, session: str) -> dict[str, Any]:
    # Search Console tek sayfalık uygulama: "yüklendi" dendiğinde düğme henüz çizilmemiş olabilir. Durum ilk
    # okumada değil, düğme görünene kadar (en çok 20 sn) beklenerek okunur.
    state = _poll(lambda: (s := t.js(session, VALIDATION_STATE_JS)) and s.get("dugme_var") and s, 20, 1.0)
    if not state:
        state = t.js(session, VALIDATION_STATE_JS)
    if not state:
        return {"durum": "hata", "mesaj": "Sayfa okunamadı"}
    if validation_state_from_text(state.get("dogrulama_metni")) == "basladi":
        return {"durum": "zaten_suruyor"}
    if not state.get("dugme_var") or not state.get("dugme_etkin"):
        return {"durum": "desteklenmiyor", "mesaj": "'Düzeltmeyi doğrula' düğmesi bulunamadı ya da pasif"}
    body_ok = not t.js(session, BODY_STARTED_JS)
    if not t.js(session, VALIDATE_CLICK_JS):
        return {"durum": "desteklenmiyor", "mesaj": "'Düzeltmeyi doğrula' düğmesine tıklanamadı"}
    d = _poll(lambda: t.js(session, VALIDATE_RESULT_JS.replace("__BODY__", json.dumps(body_ok))), 30, 2)
    if not d:
        return {"durum": "hata", "mesaj": "Düğmeye tıklandı ama sonuç iletisi okunamadı; Search Console'da"
                                          " doğrulama durumunu kontrol edin"}
    return dict(d)


def property_url(prop: str, account: int) -> str:
    return f"https://search.google.com/u/{account}/search-console?resource_id={quote(prop, safe='')}"


def chrome_path() -> str | None:
    for root in (os.environ.get("PROGRAMFILES"), os.environ.get("PROGRAMFILES(X86)"), os.environ.get("LOCALAPPDATA")):
        if root:
            cand = os.path.join(root, "Google", "Chrome", "Application", "chrome.exe")
            if os.path.exists(cand):
                return cand
    return None


def reachable(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=1.5) as r:
            return r.status == 200
    except Exception:
        return False


# Chrome simge durumunda ve arka plan sekmesinde açılır; ekran kilitliyken/kapalıyken Windows pencereyi "örtülü"
# sayar ve Chrome sayfayı yavaşlatır ya da dondurur — Search Console'un URL denetimi sonucu 2 dakikada gelmez
# ("URL denetimi sonucu gelmedi"; sabah otomatik partisinde 2026-10-23'ten beri her gün). Bu bayraklar yalnız
# PCC Chrome'u kendisi açtığında geçerlidir.
NO_THROTTLE_ARGS = ("--disable-background-timer-throttling", "--disable-backgrounding-occluded-windows",
                    "--disable-renderer-backgrounding",
                    "--disable-features=CalculateNativeWinOcclusion,IntensiveWakeUpThrottling")


WIDE_VIEWPORT = {"width": 1440, "height": 900, "deviceScaleFactor": 1, "mobile": False}


def launch(port: int, user_data_dir: Path, *, profile: str = "", url: str = "about:blank",
           minimized: bool = True, wait: float = 25.0) -> None:
    """Chrome profilini uzaktan hata ayıklama açık başlatır (profil klasörü yoksa oluşturur)."""
    exe = chrome_path()
    if not exe:
        raise ChromeError("Google Chrome bulunamadı (Program Files ya da LocalAppData altında)")
    user_data_dir.mkdir(parents=True, exist_ok=True)
    kwargs: dict[str, Any] = {"close_fds": True}
    if sys.platform == "win32":
        info = subprocess.STARTUPINFO()  # type: ignore[attr-defined]
        if minimized:
            info.dwFlags |= subprocess.STARTF_USESHOWWINDOW  # type: ignore[attr-defined]
            info.wShowWindow = 7  # SW_SHOWMINNOACTIVE: simge durumunda, odağı çalmadan
        kwargs["startupinfo"] = info
        kwargs["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
    args = [exe, f"--remote-debugging-port={port}", f"--user-data-dir={user_data_dir}"]
    if profile:
        args.append(f"--profile-directory={profile}")
    subprocess.Popen([*args, "--no-first-run", "--no-default-browser-check", *NO_THROTTLE_ARGS, url],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kwargs)
    end = time.time() + wait
    while time.time() < end:
        if reachable(port):
            return
        time.sleep(0.5)
    raise ChromeError("Chrome açıldı ama hata ayıklama bağlantı noktası hazır olmadı")


class Cdp:
    """Chrome DevTools Protokolü üzerinden en küçük istemci."""

    def __init__(self, port: int) -> None:
        import websocket

        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=3) as r:
                address = json.load(r)["webSocketDebuggerUrl"]
        except Exception as exc:
            raise ChromeError(f"Chrome'a bağlanılamadı (127.0.0.1:{port})") from exc
        self._ws_mod = websocket
        # Origin başlığı gönderilmezse Chrome yerel bağlantıyı kabul eder.
        # urlopen() başarılı olsa da el sıkışma sırasında bağlantı düşebilir (gerçek olayda görüldü:
        # WebSocketConnectionClosedException yakalanmayınca tüm google_report işi çöküyor, o mülkten sonraki
        # hiçbir proje/neden okunamıyordu) — burada da ChromeError'a çevrilir, çağıran taraf zaten bunu
        # yakalayıp o nedeni atlayıp devam ediyor.
        try:
            self.ws = websocket.create_connection(address, timeout=60, suppress_origin=True)
        except Exception as exc:
            raise ChromeError(f"Chrome WebSocket el sıkışması başarısız (127.0.0.1:{port})") from exc
        self._ids = itertools.count(1)
        # Liste verilirse komut yanıtı beklenirken gelen olaylar (konsol hatası, ağ yanıtı…) buraya eklenir.
        self.events: list[dict[str, Any]] | None = None

    def cmd(self, method: str, params: dict[str, Any] | None = None, session: str | None = None,
            timeout: float = 60) -> dict[str, Any]:
        ident = next(self._ids)
        msg: dict[str, Any] = {"id": ident, "method": method, "params": params or {}}
        if session:
            msg["sessionId"] = session
        self.ws.send(json.dumps(msg))
        end = time.time() + timeout
        while True:
            left = end - time.time()
            if left <= 0:
                raise ChromeError(f"{method}: zaman aşımı")
            self.ws.settimeout(left)
            try:
                reply = json.loads(self.ws.recv())
            except self._ws_mod.WebSocketTimeoutException as exc:
                raise ChromeError(f"{method}: zaman aşımı") from exc
            if reply.get("id") == ident:
                if "error" in reply:
                    raise ChromeError(str(reply["error"].get("message", "Chrome hatası")))
                return reply.get("result", {})
            if self.events is not None and "method" in reply:
                self.events.append(reply)

    def drain(self, seconds: float) -> None:
        """Komut göndermeden bekler; bu sürede gelen olaylar `events` listesine eklenir."""
        end = time.time() + seconds
        while (left := end - time.time()) > 0:
            self.ws.settimeout(left)
            try:
                reply = json.loads(self.ws.recv())
            except self._ws_mod.WebSocketTimeoutException:
                return
            if self.events is not None and "method" in reply:
                self.events.append(reply)

    def js(self, session: str, expression: str, timeout: float = 20) -> Any:
        r = self.cmd("Runtime.evaluate", {"expression": expression, "returnByValue": True}, session, timeout=timeout)
        return r.get("result", {}).get("value")

    def close(self) -> None:
        try:
            self.ws.close()
        except Exception:
            log.debug("CDP kapatılamadı", exc_info=True)


def _wait_load(t: Cdp, session: str, fragment: str, timeout: float = 40) -> None:
    end = time.time() + timeout
    while time.time() < end:
        try:
            v = str(t.js(session, "location.href + '|' + document.readyState", timeout=10) or "")
            if "accounts.google." in v:
                raise NotLoggedIn("DevKubbe'nin Chrome profilinde Google hesabına giriş yapılmamış")
            if fragment in v and not v.endswith("|loading"):
                return
        except NotLoggedIn:
            raise
        except ChromeError:
            pass
        time.sleep(0.5)
    raise ChromeError("Search Console sayfası yüklenmedi")


def _poll(fn: Callable[[], Any], timeout: float, interval: float = 1.0) -> Any:
    end = time.time() + timeout
    while time.time() < end:
        try:
            v = fn()
        except NotLoggedIn:
            raise
        except ChromeError:
            v = None
        if v:
            return v
        time.sleep(interval)
    return None


def _new_tab(t: Cdp) -> tuple[str, str]:
    tab = t.cmd("Target.createTarget", {"url": "about:blank", "background": True})["targetId"]
    session = t.cmd("Target.attachToTarget", {"targetId": tab, "flatten": True})["sessionId"]
    return tab, session


def request_one(t: Cdp, session: str, prop: str, url: str, account: int) -> tuple[str, str | None]:
    """Tek adres için "Dizine eklenmesini iste". Sonuç: gonderildi | kota | reddedildi | dizinde | yetki | hata."""
    t.cmd("Page.navigate", {"url": property_url(prop, account)}, session)
    _wait_load(t, session, quote(prop, safe=""))
    box = _poll(lambda: t.js(session, BOX_JS), 40)
    if box == "yetki":
        return "yetki", "Bu mülke Chrome'daki Google hesabıyla erişilemiyor"
    if not box:
        return "hata", "URL denetimi kutusu bulunamadı"
    t.cmd("Input.insertText", {"text": url}, session)
    for kind in ("keyDown", "keyUp"):
        t.cmd("Input.dispatchKeyEvent", {"type": kind, "key": "Enter", "code": "Enter",
                                         "windowsVirtualKeyCode": 13}, session)
    res = _poll(lambda: t.js(session, RESULT_JS.replace("__URL__", json.dumps(url))), 120, 1.5)
    if not res:
        return "hata", "URL denetimi sonucu gelmedi"
    if res.get("dizinde"):
        return "dizinde", None
    if not res.get("dugme") or not t.js(session, CLICK_JS):
        return "hata", "'Dizine eklenmesini iste' düğmesi bulunamadı"
    # Google önce canlı test yapar (genelde 1–2 dk).
    d = _poll(lambda: t.js(session, DIALOG_JS), 240, 2)
    if not d:
        return "hata", "İstek sonucu gelmedi (zaman aşımı)"
    return str(d["durum"]), d.get("mesaj")


class ChromeRequester:
    def __init__(self, port: int, user_data_dir: Path, profile: str = "") -> None:
        self.port = port
        self.user_data_dir = user_data_dir
        self.profile = profile

    def _ensure(self) -> bool:
        """Chrome kapalıysa açar; açtıysa True döner (iş bitince kapatılır)."""
        if reachable(self.port):
            return False
        launch(self.port, self.user_data_dir, profile=self.profile)
        return True

    def check_login(self) -> dict[str, Any]:
        """Arka plan sekmesinde Search Console'u açıp giriş yapılmış mı bakar."""
        opened, t = self._connect()
        tab = None
        try:
            tab = t.cmd("Target.createTarget", {"url": "about:blank", "background": True})["targetId"]
            session = t.cmd("Target.attachToTarget", {"targetId": tab, "flatten": True})["sessionId"]
            t.cmd("Page.navigate", {"url": "https://search.google.com/search-console"}, session)
            try:
                _wait_load(t, session, "search-console")
                return {"logged_in": True}
            except NotLoggedIn:
                return {"logged_in": False}
        finally:
            self._finish(t, tab, opened)

    def request(self, items: list[tuple[str, str]], on_result: OnResult, *, target: int,
                accounts: dict[str, int], stop: Callable[[], bool]) -> dict[str, int]:
        opened, t = self._connect()
        tab = None
        learned = dict(accounts)
        sent = errors = 0
        unreachable: set[str] = set()
        try:
            tab = t.cmd("Target.createTarget", {"url": "about:blank", "background": True})["targetId"]
            session = t.cmd("Target.attachToTarget", {"targetId": tab, "flatten": True})["sessionId"]
            # Arka plan sekmesinde kutu odak almaz ve yazılan adres gitmez; sayfa odaklıymış gibi davransın.
            t.cmd("Emulation.setFocusEmulationEnabled", {"enabled": True}, session)
            # Simge durumundaki Chrome'da arka plan sekmesi ~500 px geniş açılır; Search Console o genişlikte URL
            # denetimi kutusunu gizler, yazılan adres gitmez ("URL denetimi sonucu gelmedi", 2026-11-05'ten beri).
            t.cmd("Emulation.setDeviceMetricsOverride", WIDE_VIEWPORT, session)
            for prop, url in items:
                if stop():
                    break
                if prop in unreachable:
                    on_result(prop, url, "yetki", "Bu mülke Chrome'daki Google hesabıyla erişilemiyor")
                    continue
                tries = [learned[prop]] if prop in learned else list(ACCOUNTS)
                result, message = "hata", None
                try:
                    for acc in tries:
                        result, message = request_one(t, session, prop, url, acc)
                        if result != "yetki":
                            learned[prop] = acc
                            break
                except NotLoggedIn:
                    raise
                except ChromeError as exc:
                    result, message = "hata", str(exc)
                if result == "yetki":
                    unreachable.add(prop)
                on_result(prop, url, result, message)
                errors = errors + 1 if result == "hata" else 0
                sent += result == "gonderildi"
                # Faz 63: hak Google hesabı başına (Faz 49 ölçümü) — bir mülkte "kota" gelince diğerleri de dolu.
                if result == "kota" or errors >= 3 or (target and sent >= target):
                    break
        finally:
            self._finish(t, tab, opened)
        return learned

    def read_reports(self, props: list[str], accounts: dict[str, int],
                     on_result: Callable[[str, dict[str, Any]], None],
                     stop: Callable[[], bool]) -> dict[str, int]:
        opened, t = self._connect()
        tab = None
        learned = dict(accounts)
        try:
            tab = t.cmd("Target.createTarget", {"url": "about:blank", "background": True})["targetId"]
            session = t.cmd("Target.attachToTarget", {"targetId": tab, "flatten": True})["sessionId"]
            for prop in props:
                if stop():
                    break
                tries = [learned[prop]] if prop in learned else list(ACCOUNTS)
                try:
                    result = read_report_one(t, session, prop, tries)
                except NotLoggedIn:
                    raise
                except ChromeError as exc:
                    result = {"hata": str(exc)}
                if "hesap" in result:
                    learned[prop] = result["hesap"]
                on_result(prop, result)
        finally:
            self._finish(t, tab, opened)
        return learned

    def read_reason(self, prop: str, reason_tr: str, item_key: str | None, account: int,
                    examples_max: int) -> dict[str, Any]:
        out: dict[str, Any] = {}

        def keep(_key: Any, result: dict[str, Any]) -> None:
            out.update(result)

        self.read_reasons([(None, prop, reason_tr, item_key, account)], examples_max, keep, stop=lambda: False)
        return out

    def read_reasons(self, items: list[tuple[Any, str, str, str | None, int]], examples_max: int,
                     on_result: Callable[[Any, dict[str, Any]], None], stop: Callable[[], bool]) -> None:
        """Birden çok nedenin ayrıntısını TEK Chrome oturumunda okur. `items`: (anahtar, mülk, neden, item_key,
        hesap). Her neden için ayrı açıp kapatmak (eski `read_reason` döngüsü) kapanmakta olan Chrome'a bir
        sonraki nedenin bağlanmasına yol açıyordu: port hâlâ yanıt verdiği için "açık" sanılıyor, bağlantı
        düşüyordu — nedenler bir okunup bir okunamıyordu (2026-10-20, bir sitede: 6 nedende örnek adres 0).
        Tek nedende Chrome hatası olursa sonuç {'hata': ...} olarak bildirilir, sekme yenilenip devam edilir."""
        if not items:
            return
        opened, t = self._connect()
        tab = None
        try:
            tab, session = _new_tab(t)
            for key, prop, reason_tr, item_key, account in items:
                if stop():
                    break
                try:
                    result = read_reason_one(t, session, prop, reason_tr, item_key, account, examples_max)
                except NotLoggedIn:
                    raise
                except ChromeError as exc:
                    on_result(key, {"hata": str(exc)})
                    # Takılan sekme bir sonraki nedeni de bozmasın: kapatılıp yenisi açılır.
                    with contextlib.suppress(Exception):
                        t.cmd("Target.closeTarget", {"targetId": tab}, timeout=10)
                    tab = None
                    tab, session = _new_tab(t)  # bağlantının kendisi koptuysa ChromeError çağırana gider
                    continue
                on_result(key, result)
        finally:
            self._finish(t, tab, opened)

    def _finish(self, t: Cdp, tab: str | None, opened: bool) -> None:
        """Sekmeyi kapatır; Chrome'u bu çağrı açtıysa kapatır ve hata ayıklama portunun gerçekten kapanmasını
        bekler — yoksa hemen ardından gelen çağrı kapanmakta olan Chrome'u "açık" sanıp bağlanamıyor."""
        if tab and not opened:
            with contextlib.suppress(Exception):
                t.cmd("Target.closeTarget", {"targetId": tab}, timeout=10)
        if opened:
            with contextlib.suppress(Exception):
                t.cmd("Browser.close", timeout=10)
        t.close()
        if opened:
            end = time.time() + 15
            while time.time() < end and reachable(self.port):
                time.sleep(0.5)

    def _connect(self) -> tuple[bool, Cdp]:
        """Chrome'u gerekirse açar ve bağlanır. "Tümünü düzeltmeyi uygula" art arda işler kuyruğa koyar: bir
        önceki iş Chrome'u kapatırken port bir an daha yanıt verebiliyor ve bağlantı düşüyordu (2026-10-20, İslam
        Tur: "Chrome'a bağlanılamadı"). Birkaç saniye arayla yeniden denenir."""
        for attempt in range(3):
            opened = self._ensure()
            try:
                return opened, Cdp(self.port)
            except ChromeError:
                if attempt == 2:
                    raise
                time.sleep(3)
        raise ChromeError(f"Chrome'a bağlanılamadı (127.0.0.1:{self.port})")

    def validate_fix(self, prop: str, item_key: str | None, account: int,
                     reason_tr: str | None = None) -> dict[str, Any]:
        opened, t = self._connect()
        tab = None
        try:
            tab, session = _new_tab(t)
            return validate_fix_one(t, session, prop, item_key, account, reason_tr)
        finally:
            self._finish(t, tab, opened)


class FakeRequester:
    """Testler için: önceden belirlenmiş sonuçları döner; ağ ya da Chrome kullanmaz."""

    def __init__(self, results: dict[str, str] | None = None, default: str = "gonderildi",
                 logged_in: bool = True, reports: dict[str, dict[str, Any]] | None = None,
                 reasons: dict[str, dict[str, Any]] | None = None,
                 validations: dict[str, dict[str, Any]] | None = None) -> None:
        self.results = results or {}
        self.default = default
        self.logged_in = logged_in
        self.calls: list[tuple[str, str]] = []
        self.reports = reports or {}
        self.report_calls: list[str] = []
        # reasons: {reason_tr: {ilk_tespit, dogrulama_metni, etkilenen, ornekler, item_key}}
        self.reasons = reasons or {}
        self.reason_calls: list[str] = []
        # validations: {item_key: {durum, mesaj?}}
        self.validations = validations or {}
        self.validate_calls: list[str] = []

    def check_login(self) -> dict[str, Any]:
        return {"logged_in": self.logged_in}

    def request(self, items: list[tuple[str, str]], on_result: OnResult, *, target: int,
                accounts: dict[str, int], stop: Callable[[], bool]) -> dict[str, int]:
        if not self.logged_in:
            raise NotLoggedIn("DevKubbe'nin Chrome profilinde Google hesabına giriş yapılmamış")
        sent = errors = 0
        learned = dict(accounts)
        for prop, url in items:
            if stop():
                break
            self.calls.append((prop, url))
            result = self.results.get(url, self.default)
            on_result(prop, url, result, None)
            learned.setdefault(prop, 0)
            errors = errors + 1 if result == "hata" else 0
            sent += result == "gonderildi"
            if result == "kota" or errors >= 3 or (target and sent >= target):
                break
        return learned

    def read_reports(self, props: list[str], accounts: dict[str, int],
                     on_result: Callable[[str, dict[str, Any]], None],
                     stop: Callable[[], bool]) -> dict[str, int]:
        if not self.logged_in:
            raise NotLoggedIn("DevKubbe'nin Chrome profilinde Google hesabına giriş yapılmamış")
        learned = dict(accounts)
        for prop in props:
            if stop():
                break
            self.report_calls.append(prop)
            result = self.reports.get(prop, {"hata": "yetki"})
            if "hesap" not in result and "hata" not in result:
                result = {**result, "hesap": accounts.get(prop, 0)}
            if "hesap" in result:
                learned[prop] = result["hesap"]
            on_result(prop, result)
        return learned

    def read_reason(self, prop: str, reason_tr: str, item_key: str | None, account: int,
                    examples_max: int) -> dict[str, Any]:
        if not self.logged_in:
            raise NotLoggedIn("DevKubbe'nin Chrome profilinde Google hesabına giriş yapılmamış")
        self.reason_calls.append(reason_tr)
        result = self.reasons.get(reason_tr, {"hata": "satir_bulunamadi"})
        if "hata" not in result:
            result = {**result, "hesap": account, "ornekler": (result.get("ornekler") or [])[:examples_max]}
        return result

    def read_reasons(self, items: list[tuple[Any, str, str, str | None, int]], examples_max: int,
                     on_result: Callable[[Any, dict[str, Any]], None], stop: Callable[[], bool]) -> None:
        for key, prop, reason_tr, item_key, account in items:
            if stop():
                break
            on_result(key, self.read_reason(prop, reason_tr, item_key, account, examples_max))

    def validate_fix(self, prop: str, item_key: str | None, account: int,
                     reason_tr: str | None = None) -> dict[str, Any]:
        if not self.logged_in:
            raise NotLoggedIn("DevKubbe'nin Chrome profilinde Google hesabına giriş yapılmamış")
        # item_key bilinmiyorsa gerçek istemci rapordaki satırdan öğrenir; taklitte `reasons` sözlüğündeki
        # item_key kullanılır.
        learned = item_key or (self.reasons.get(reason_tr or "") or {}).get("item_key")
        self.validate_calls.append(learned or "")
        if not learned:
            return {"durum": "desteklenmiyor", "mesaj": "Neden Search Console raporunda bulunamadı"}
        result = dict(self.validations.get(learned, {"durum": "hata", "mesaj": "Taklit sonucu tanımlı değil"}))
        return result if item_key else {**result, "item_key": learned}
