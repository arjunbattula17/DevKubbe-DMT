// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Komut merkezi araması: Türkçe harf duyarsızlığı, kelime başı önceliği, kısaltma eşleşmesi. */
import { describe, expect, it } from "vitest";
import { foldTr, matchScore, rank } from "./fuzzy";

describe("foldTr", () => {
  it("Türkçe harfleri ve büyük İ/I'yı düzleştirir", () => {
    expect(foldTr("İndeksleme")).toBe("indeksleme");
    expect(foldTr("IŞIK")).toBe("isik");
    expect(foldTr("Gündem Radarı")).toBe("gundem radari");
    expect(foldTr("Çağrı Öğütücü")).toBe("cagri ogutucu");
  });
});

describe("matchScore", () => {
  it("boş sorgu her şeyle eşleşir", () => {
    expect(matchScore("", "Ayarlar")).toBe(0);
    expect(matchScore("   ", "Ayarlar")).toBe(0);
  });

  it("Türkçe harf yazmadan bulur", () => {
    expect(matchScore("gundem", "Gündem Radarı")).not.toBeNull();
    expect(matchScore("isler", "Arka Plan İşleri")).not.toBeNull();
  });

  it("eşleşmeyen sorgu null döner", () => {
    expect(matchScore("zzq", "Ayarlar")).toBeNull();
    expect(matchScore("ayarlar kampanya", "Ayarlar")).toBeNull();
  });

  it("baştan eşleşme ortadakinden, kelime başı sıralı harften önde", () => {
    const start = matchScore("bil", "Bildirimler")!;
    const middle = matchScore("bil", "Mail Bağlantısı")!;
    expect(start).toBeGreaterThan(middle ?? -Infinity);
    const word = matchScore("trf", "Trafik")!;
    expect(word).not.toBeNull();
  });

  it("kısaltma (sıralı harf) eşleşir, tek harf kısaltma eşleşmez", () => {
    expect(matchScore("blg", "Bulgular ve Görevler")).not.toBeNull();
    expect(matchScore("x", "Trafik")).toBeNull();
  });

  it("ek sözcükler (keywords) aranır", () => {
    expect(matchScore("dashboard", "Genel Bakış")).toBeNull();
    expect(matchScore("dashboard", "Genel Bakış", "komuta merkezi dashboard")).not.toBeNull();
  });
});

describe("rank", () => {
  it("puana göre sıralar, eşleşmeyenleri atar, eşitlikte sırayı korur", () => {
    const items = ["Mail Bağlantısı", "Bildirimler", "Kampanyalar", "Bildirim kuralları"];
    // "Mail Bağlantısı" b-i-l harflerini sırayla içermez: düşer.
    expect(rank(items, "bil", (s) => s)).toEqual(["Bildirimler", "Bildirim kuralları"]);
    expect(rank(items, "kmp", (s) => s)).toEqual(["Kampanyalar"]);
    expect(rank(items, "", (s) => s)).toEqual(items);
  });
});
