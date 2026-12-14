// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { describe, expect, it } from "vitest";
import { ayniGun, bayt, bulunmaEki, degisim, gelisAraligi, gun, kacGunOnce, saat, saatAraligi, sayi, tarihSaat } from "./format";

describe("degisim (önceki döneme göre)", () => {
  it("artış: oran ve adet", () => {
    expect(degisim(1243, 1110)).toEqual({ yon: "up", metin: "▲ %12 (+133)" });
  });
  it("düşüş", () => {
    expect(degisim(80, 100)).toEqual({ yon: "down", metin: "▼ %20 (−20)" });
  });
  it("10 katı aşan artışta çarpan", () => {
    expect(degisim(470, 10)?.metin).toBe("▲ 47× (+460)");
  });
  it("önceki sıfırsa 'yeni', ikisi de sıfırsa düz", () => {
    expect(degisim(5, 0)).toEqual({ yon: "new", metin: "yeni" });
    expect(degisim(0, 0)?.yon).toBe("flat");
  });
  it("ölçülmemiş değer için sonuç yok (sıfır sayılmaz)", () => {
    expect(degisim(null, 10)).toBeNull();
    expect(degisim(10, undefined)).toBeNull();
  });
});

describe("Türkçe biçimler", () => {
  it("binlik ayırıcı nokta", () => {
    expect(sayi(12890)).toBe("12.890");
  });
  it("ölçülmemiş değer tire gösterir", () => {
    expect(sayi(null)).toBe("—");
  });
  it("bayt", () => {
    expect(bayt(7_454_720)).toBe("7,1 MB");
  });
  it("gün: aynı yılda yıl yazılmaz, başka yılda yazılır", () => {
    const now = new Date("2026-10-15T12:00:00Z");
    expect(gun("2026-10-13", now)).toBe("13 Eki");
    expect(gun("2024-03-11", now)).toBe("11 Mar 2024");
  });
  it("saatsiz gün değerine saat eklenmez", () => {
    expect(tarihSaat("2026-10-13")).toBe("13.10.2026");
    expect(tarihSaat("2026-10-13T09:30:00Z")).toBe("13.10.2026 12:30");
  });
  it("aralık", () => {
    expect(saatAraligi(86400)).toBe("1 gün");
    expect(saatAraligi(6 * 3600)).toBe("6 saat");
  });
  it("saat ve gün Türkiye saatiyle", () => {
    expect(saat("2026-10-13T21:05:00Z")).toBe("00:05");
    expect(ayniGun("2026-10-13T20:30:00Z", "2026-10-13T21:30:00Z")).toBe(false); // TR'de 23:30 ve ertesi gün 00:30
    expect(ayniGun("2026-10-13T06:00:00Z", "2026-10-13T18:00:00Z")).toBe(true);
  });
  it("kaç gün önce: Türkiye takvim günüyle", () => {
    const now = new Date("2026-10-16T08:00:00Z"); // TR 11:00
    expect(kacGunOnce("2026-10-16T05:00:00Z", now)).toBe(0);
    expect(kacGunOnce("2026-10-15T22:30:00Z", now)).toBe(0); // TR 16 Eki 01:30
    expect(kacGunOnce("2026-10-15T20:00:00Z", now)).toBe(1); // TR 15 Eki 23:00
    expect(kacGunOnce("2026-10-13T12:00:00Z", now)).toBe(3);
    expect(kacGunOnce("bozuk", now)).toBeNull();
  });
});

describe("gelisAraligi (yeni verinin görülme saatleri)", () => {
  it("saatleri kapsayan en dar aralık", () => {
    expect(gelisAraligi(["2026-10-10T00:10:00Z", "2026-10-11T01:20:00Z", "2026-10-12T02:00:00Z"])).toBe("03:10 – 05:00");
  });
  it("gece yarısını aşan aralık", () => {
    expect(gelisAraligi(["2026-10-10T20:30:00Z", "2026-10-11T21:40:00Z", "2026-10-12T20:50:00Z"])).toBe("23:30 – 00:40");
  });
  it("kayıt yoksa aralık yok; tek kayıtta aynı saat", () => {
    expect(gelisAraligi([])).toBeNull();
    expect(gelisAraligi(["2026-10-10T09:15:00Z"])).toBe("12:15 – 12:15");
  });
  it("saatin bulunma eki söylenişe göre", () => {
    expect(bulunmaEki("09:40")).toBe("'ta"); // kırkta
    expect(bulunmaEki("10:30")).toBe("'da"); // otuzda
    expect(bulunmaEki("11:05")).toBe("'te"); // beşte
    expect(bulunmaEki("12:00")).toBe("'de"); // on ikide
    expect(bulunmaEki("16:00")).toBe("'da"); // on altıda
    expect(bulunmaEki("20:00")).toBe("'de"); // yirmide
    expect(bulunmaEki("00:00")).toBe("'da"); // sıfırda
  });
});
