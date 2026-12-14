// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Hareket tercihi ve ayrı sayfa açılışı tercihi (0.7.49). */
import { afterEach, describe, expect, it } from "vitest";
import { applyMotionAttributes, hasQualityChoice, nextQuality, pageOpenActive, pageOpenEnabled, qualityReduced, resolveQuality, sceneTierFor, setPageOpen, setQuality } from "./motion";

afterEach(() => {
  localStorage.clear();
});

describe("hareket", () => {
  it("kullanıcı seçimi sistem ayarından önce gelir", () => {
    expect(resolveQuality(null, false)).toBe("yuksek");
    expect(resolveQuality("yuksek", true)).toBe("yuksek");
    expect(resolveQuality("performans", false)).toBe("performans");
    expect(hasQualityChoice()).toBe(false);
    setQuality("dengeli");
    expect(hasQualityChoice()).toBe(true);
  });

  it("kök öğeye hareket ve kalite işaretleri yazılır (CSS kuralları bunlara bakar)", () => {
    applyMotionAttributes("kapali");
    expect(document.documentElement.dataset.kalite).toBe("kapali");
    expect(document.documentElement.dataset.hareket).toBe("azaltilmis");
    applyMotionAttributes("dengeli");
    expect(document.documentElement.dataset.kalite).toBe("dengeli");
    expect(document.documentElement.dataset.hareket).toBe("tam");
  });
});

describe("sayfa açılışı", () => {
  it("varsayılan açık; anahtar yalnız açılışı kapatır, hareketi değiştirmez", () => {
    expect(pageOpenEnabled()).toBe(true);
    expect(pageOpenActive()).toBe(true);
    setPageOpen(false);
    expect(pageOpenEnabled()).toBe(false);
    expect(pageOpenActive()).toBe(false);
    expect(localStorage.getItem("pcc.hareket")).toBeNull();
    setPageOpen(true);
    expect(pageOpenActive()).toBe(true);
  });

  it("hareket azaltılmışsa açılış oynamaz (tercih açık kalsa da)", () => {
    setQuality("performans");
    expect(pageOpenEnabled()).toBe(true);
    expect(pageOpenActive()).toBe(false);
  });
});

describe("animasyon kalitesi (Faz 85)", () => {
  it("seçim yoksa sistem ayarına göre varsayılan", () => {
    expect(resolveQuality(null, false)).toBe("yuksek");
    expect(resolveQuality(null, true)).toBe("performans");
    expect(resolveQuality("dengeli", true)).toBe("dengeli");
  });

  it("kapalı ve performans azaltılmış sayılır; 3B kademe sınırı", () => {
    expect(qualityReduced("kapali")).toBe(true);
    expect(qualityReduced("performans")).toBe(true);
    expect(qualityReduced("dengeli")).toBe(false);
    expect(sceneTierFor("kapali")).toBeNull();
    expect(sceneTierFor("performans")).toBe("low");
    expect(sceneTierFor("dengeli")).toBe("medium");
    expect(sceneTierFor("yuksek")).toBeUndefined();
  });

  it("menü düğmesi kademeleri sırayla dolaşır", () => {
    expect(nextQuality("kapali")).toBe("performans");
    expect(nextQuality("yuksek")).toBe("kapali");
  });

  it("yeni kayıt eski anahtarı da yazar; eski kayıt karşılığına çevrilir", () => {
    setQuality("dengeli");
    expect(localStorage.getItem("pcc.animasyon")).toBe("dengeli");
    expect(localStorage.getItem("pcc.hareket")).toBe("tam");
    expect(pageOpenActive()).toBe(true);
    setQuality("kapali");
    expect(localStorage.getItem("pcc.hareket")).toBe("azaltilmis");
    expect(pageOpenActive()).toBe(false);
    localStorage.clear();
    localStorage.setItem("pcc.hareket", "azaltilmis");
    expect(pageOpenActive()).toBe(false);
  });
});
