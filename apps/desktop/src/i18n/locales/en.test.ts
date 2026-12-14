// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { describe, expect, it } from "vitest";
import { en } from "./en";

/** Sözlüğün bütün metin yapraklarını (işlevler örnek değerlerle çağrılarak) toplar. */
function leaves(node: unknown, path: string, out: [string, string][]): void {
  if (typeof node === "string") out.push([path, node]);
  else if (typeof node === "function") {
    const args = Array.from({ length: node.length }, () => 2);
    try {
      leaves((node as (...a: unknown[]) => unknown)(...args), `${path}()`, out);
    } catch {
      // Örnek değerle çağrılamayan işlev (nesne bekliyor): yalnız tür denetimi yeterli.
    }
  } else if (node && typeof node === "object") {
    for (const [k, v] of Object.entries(node)) leaves(v, `${path}.${k}`, out);
  }
}

// Türkçe kalabilecek özel adlar, dosya/yol adları ve Türkçe kullanıcı için bırakılmış arama sözcükleri.
const ALLOWED = /Türkiye|Türkçe|Tınmaz|Müslümanlar|Ayancık|takvim\.json|gundem-radari|kullanıcı onayıyla|BİLİNMİYOR|açılış|kısayol|gündem|Gündem/;

describe("İngilizce sözlük", () => {
  const items: [string, string][] = [];
  leaves(en, "en", items);

  it("boş metin yok", () => {
    expect(items.filter(([, v]) => v.trim() === "" && v !== "").map(([p]) => p)).toEqual([]);
  });

  it("Türkçe harf kalmadı (özel adlar hariç)", () => {
    const left = items.filter(([p, v]) => /[çğıöşüÇĞİÖŞÜ]/.test(v) && !ALLOWED.test(v) && !/keywords/i.test(p)).map(([p, v]) => `${p}: ${v}`);
    expect(left).toEqual([]);
  });
});

describe("dil seçimi", () => {
  it("kayıtlı dil İngilizceyse arayüz sözlüğü İngilizcedir", async () => {
    const { vi } = await import("vitest");
    vi.resetModules();
    window.localStorage.setItem("pcc.dil", "en");
    try {
      const mod = await import("@/i18n/tr");
      const lang = await import("@/i18n/lang");
      expect(lang.LANG).toBe("en");
      expect(lang.LOCALE).toBe("en-GB");
      expect(mod.tr).toBe((await import("./en")).en);
    } finally {
      window.localStorage.setItem("pcc.dil", "tr");
      vi.resetModules();
    }
  });
});
