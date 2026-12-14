// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { describe, expect, it } from "vitest";
import { checkStrategy, headingKey } from "./strategy";

const SECTIONS = ["Görsel kuralları", "Yasaklar", "Kanıt: tıklama getiren yazılar"];

describe("makale stratejisi denetimi", () => {
  it("başlık anahtarı Türkçe harf ve büyük harf farkına bakmaz", () => {
    expect(headingKey("GÖRSEL KURALLARI")).toBe(headingKey("Görsel kuralları"));
    expect(headingKey("Kanıt: tıklama getiren yazılar")).toBe("kanittiklamagetirenyazilar");
    expect(headingKey("İçerik")).toBe("icerik");
  });

  it("eksik bölümleri ve kelime sayısını bulur", () => {
    const text = "# Site\n\n## GORSEL KURALLARI ##\nbir iki üç\n\n## Kanıt: tıklama getiren yazılar\ndört\n";
    const c = checkStrategy(text, SECTIONS, 5);
    expect(c.missing).toEqual(["Yasaklar"]);
    expect(c.words).toBeGreaterThanOrEqual(10);
    expect(c.ok).toBe(false);
    expect(checkStrategy(`${text}\n## Yasaklar\nbeş\n`, SECTIONS, 5).ok).toBe(true);
    expect(checkStrategy(`${text}\n## Yasaklar\n`, SECTIONS, 500).ok).toBe(false);
  });
});
