// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { describe, expect, it } from "vitest";
import { SETTINGS_MENU } from "@/features/system/settingsMenu";
import { DEFAULT_COLLAPSED, NAV, navGroupOf } from "@/nav";
import { bulunmaEki, ilgiEki, tr } from "./tr";

/** Kurulu CodeMirror paketlerinin arayüzde gösterdiği tüm İngilizce ifadeler (sürüm yükseltmesinde yenileri yakalanır). */
function codemirrorPhrases(): Set<string> {
  const app = createRequire(import.meta.url);
  const uiw = createRequire(app.resolve("@uiw/react-codemirror"));
  const basic = createRequire(uiw.resolve("@uiw/codemirror-extensions-basic-setup"));
  const found = new Set<string>();
  for (const pkg of ["search", "view", "language", "commands", "lint", "autocomplete"]) {
    const src = readFileSync(basic.resolve(`@codemirror/${pkg}`), "utf8");
    // phrase(view, "Find") · phrase("Go to line") · phrase(this.open ? "Fold line" : "Unfold line")
    for (const [, p] of src.matchAll(/phrase\((?:view, )?"([^"]+)"/g)) if (p) found.add(p);
    for (const [, a, b] of src.matchAll(/phrase\([^()"]*\? "([^"]+)" : "([^"]+)"\)/g)) {
      if (a) found.add(a);
      if (b) found.add(b);
    }
  }
  return found;
}

describe("kod düzenleyici (CodeMirror)", () => {
  it("yerleşik İngilizce metinlerin hepsinin Türkçesi var", () => {
    const phrases = codemirrorPhrases();
    expect(phrases.size).toBeGreaterThan(20);
    const missing = [...phrases].filter((p) => !tr.codeEditor.phrases[p] || tr.codeEditor.phrases[p] === p);
    expect(missing).toEqual([]);
  });
});

describe("bulunma eki (çekirdekteki pcc.i18n.locative ile aynı)", () => {
  const beklenen: Record<number, string> = {
    0: "'da", 1: "'de", 2: "'de", 3: "'te", 4: "'te", 5: "'te", 6: "'da", 7: "'de", 8: "'de", 9: "'da",
    10: "'da", 11: "'de", 14: "'te", 16: "'da", 18: "'de", 20: "'de", 30: "'da", 40: "'ta", 50: "'de",
    60: "'ta", 70: "'te", 80: "'de", 90: "'da", 100: "'de",
  };
  for (const [n, ek] of Object.entries(beklenen)) {
    it(`${n} → ${ek}`, () => expect(bulunmaEki(Number(n))).toBe(ek));
  }
});

describe("menü", () => {
  it("her öğenin Türkçe etiketi var ve yollar tekil", () => {
    const items = NAV.flatMap((g) => g.items);
    for (const item of items) expect(item.label.length).toBeGreaterThan(1);
    expect(new Set(items.map((i) => i.path)).size).toBe(items.length);
  });
  it("menüde aynı simge iki kez kullanılmaz", () => {
    const icons = NAV.flatMap((g) => g.items).map((i) => i.icon);
    expect(new Set(icons).size).toBe(icons.length);
  });
  it("grup kimlikleri tekil; varsayılan kapalı gruplar menüde var", () => {
    const keys = NAV.map((g) => g.key);
    expect(new Set(keys).size).toBe(keys.length);
    for (const key of DEFAULT_COLLAPSED) expect(keys).toContain(key);
  });
  it("Ayarlar bölüm menüsünde yollar, anahtarlar ve simgeler tekil", () => {
    const items = SETTINGS_MENU.flatMap((g) => g.items);
    expect(new Set(items.map((i) => i.path)).size).toBe(items.length);
    expect(new Set(items.map((i) => i.icon)).size).toBe(items.length);
    for (const item of items) expect(tr.settings.menu.items[item.key].length).toBeGreaterThan(1);
  });
  it("açık sayfanın grubu alt sayfalarda da bulunur", () => {
    expect(navGroupOf("/")).toBe("general");
    expect(navGroupOf("/bildirimler")).toBe("general");
    for (const path of ["/blog", "/yayin", "/indeksleme", "/gorseller"]) expect(navGroupOf(path)).toBe("blog");
    expect(navGroupOf("/kontroller")).toBe("seo");
    expect(navGroupOf("/gorevler")).toBe("work");
    // Ayarlar'ın içinde açılan eski adresler de "Ayarlar"ı (Sistem grubu) seçili gösterir.
    for (const path of ["/ayarlar", "/ayarlar/tarama", "/projeler", "/projeler/kesif", "/stratejiler/genel-seo", "/kurallar/BLOG-001", "/claude", "/denetim", "/yedekler"])
      expect(navGroupOf(path), path).toBe("system");
    // Proje ayrıntısı Ayarlar düzeninin dışında tam genişlikte açılır.
    expect(navGroupOf("/projeler/7")).toBeUndefined();
    expect(navGroupOf("/sayfalar/12")).toBeUndefined();
    expect(navGroupOf("/blogger")).toBeUndefined();
  });
});

describe("ilgiEki", () => {
  it("ünlü uyumuna ve kaynaştırmaya göre ek seçer", () => {
    expect(ilgiEki("Deniz")).toBe("Deniz'in");
    expect(ilgiEki("Murat")).toBe("Murat'ın");
    expect(ilgiEki("Ayşe")).toBe("Ayşe'nin");
    expect(ilgiEki("Burak")).toBe("Burak'ın");
    expect(ilgiEki("Yusuf")).toBe("Yusuf'un");
    expect(ilgiEki("Gül")).toBe("Gül'ün");
    expect(ilgiEki("Ali")).toBe("Ali'nin");
    expect(tr.jobs.onComputer("Deniz", "Dizüstü")).toBe("Deniz'in bilgisayarında (Dizüstü)");
  });
});
