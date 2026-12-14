// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Türkçe biçimlendiriciler (gsc-panel/static/ortak.js'teki mantıktan uyarlandı). */
import { tr } from "@/i18n/tr";
import { LOCALE, TIME_ZONE } from "@/i18n/lang";

const nf = new Intl.NumberFormat(LOCALE);
const nf1 = new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 1, minimumFractionDigits: 1 });
const pct = new Intl.NumberFormat(LOCALE, { style: "percent", maximumFractionDigits: 1 });
const dateTime = new Intl.DateTimeFormat(LOCALE, {
  day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit", timeZone: TIME_ZONE,
});
const dateOnly = new Intl.DateTimeFormat(LOCALE, { day: "numeric", month: "short", timeZone: "UTC" });
const dateOnlyYear = new Intl.DateTimeFormat(LOCALE, { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
/** Saatsiz gün değeri ('2026-10-13'): GSC ve takvim günleri saat dilimsizdir. */
const DAY_ONLY = /^\d{4}-\d{2}-\d{2}$/;
const dayMonthYear = new Intl.DateTimeFormat(LOCALE, { day: "2-digit", month: "2-digit", year: "numeric", timeZone: TIME_ZONE });

export const sayi = (n: number | null | undefined) => (n === null || n === undefined ? tr.common.dash : nf.format(n));
export const ondalik = (n: number | null | undefined) => (n === null || n === undefined ? tr.common.dash : nf1.format(n));
export const yuzde = (n: number | null | undefined) => (n === null || n === undefined ? tr.common.dash : pct.format(n));

/** Adresin yol kısmı (`https://site.com/sitemap.xml` → `/sitemap.xml`); ayrıştırılamazsa olduğu gibi. */
export function adresYolu(url: string): string {
  try {
    const u = new URL(url);
    return `${u.pathname}${u.search}` || url;
  } catch {
    return url;
  }
}

export function tarihSaat(iso: string | null | undefined): string {
  if (!iso) return tr.common.dash;
  // Saatsiz gün UTC gece yarısı sayılıp "03:00" gibi uydurma bir saatle yazılmaz.
  if (DAY_ONLY.test(iso)) return tarih(iso);
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? tr.common.dash : dateTime.format(d);
}

/** Yalnızca tarih (Türkiye saatiyle): 01.10.2026 */
export function tarih(iso: string | null | undefined): string {
  if (!iso) return tr.common.dash;
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? tr.common.dash : dayMonthYear.format(d);
}

/** 'YYYY-MM-DD' günlerini kısa Türkçe biçimde yazar (GSC günleri saat dilimsizdir); başka yıldaysa yıl eklenir. */
export function gun(isoDay: string, now: Date = new Date()): string {
  const d = new Date(`${isoDay}T12:00:00Z`);
  if (Number.isNaN(d.getTime())) return isoDay;
  return (d.getUTCFullYear() === now.getFullYear() ? dateOnly : dateOnlyYear).format(d);
}

/** Yıl her zaman yazılır (geçmişe uzanan kayıtlar, ör. etki takvimi notları). */
export function gunYil(isoDay: string): string {
  const d = new Date(`${isoDay}T12:00:00Z`);
  return Number.isNaN(d.getTime()) ? isoDay : dateOnlyYear.format(d);
}

export function once(iso: string | null | undefined): string {
  if (!iso) return tr.common.dash;
  const diff = (Date.now() - new Date(iso).getTime()) / 1000;
  if (diff < 60) return tr.format.justNow;
  if (diff < 3600) return tr.format.minutesAgo(Math.floor(diff / 60));
  if (diff < 86400) return tr.format.hoursAgo(Math.floor(diff / 3600));
  return tr.format.daysAgo(Math.floor(diff / 86400));
}

/** Verilen ana kadar kalan tam gün (geçmişse negatif). */
export function gunKaldi(iso: string | null | undefined): number | null {
  if (!iso) return null;
  const t = new Date(iso).getTime();
  return Number.isNaN(t) ? null : Math.floor((t - Date.now()) / 86400000);
}

/** Zaman gelecekte mi (ör. deploy bekleme süresi sürüyor mu)? */
export function gelecekte(iso: string | null | undefined): boolean {
  if (!iso) return false;
  const t = new Date(iso).getTime();
  return !Number.isNaN(t) && t > Date.now();
}

export function bayt(n: number | null | undefined): string {
  if (n === null || n === undefined) return tr.common.dash;
  const units = ["B", "KB", "MB", "GB"];
  let v = n;
  let i = 0;
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024;
    i += 1;
  }
  return `${i === 0 ? v : nf1.format(v)} ${units[i]}`;
}

const hourMinute = new Intl.DateTimeFormat(LOCALE, { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: TIME_ZONE });

/** Türkiye saatiyle "14:05". */
export function saat(iso: string | null | undefined): string {
  if (!iso) return tr.common.dash;
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? tr.common.dash : hourMinute.format(d);
}

/** İki an Türkiye takviminde aynı günde mi? */
export function ayniGun(a: string, b: string): boolean {
  const x = new Date(a);
  const y = new Date(b);
  return !Number.isNaN(x.getTime()) && !Number.isNaN(y.getTime()) && dayMonthYear.format(x) === dayMonthYear.format(y);
}

const isoDayTr = new Intl.DateTimeFormat("en-CA", { year: "numeric", month: "2-digit", day: "2-digit", timeZone: TIME_ZONE });

/** Kaç gün önce (Türkiye takvimiyle): bugün 0, dün 1; geçersiz değerde null. */
export function kacGunOnce(iso: string, now: Date = new Date()): number | null {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return null;
  const day = (x: Date) => Date.parse(`${isoDayTr.format(x)}T00:00:00Z`);
  return Math.round((day(now) - day(d)) / 86400000);
}

function gununDakikasi(iso: string): number | null {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return null;
  const parts = hourMinute.formatToParts(d);
  const part = (type: string) => Number(parts.find((p) => p.type === type)?.value ?? Number.NaN);
  const value = part("hour") * 60 + part("minute");
  return Number.isNaN(value) ? null : value;
}

const ikiHane = (n: number) => String(n).padStart(2, "0");

/** Yeni verinin görülme saatlerini kapsayan en dar aralık (Türkiye saati), gsc-panel `saatAraligi`. Gece yarısını
 * aşabilir (ör. 23:30 – 00:40): saatler daire üzerinde düşünülür, en büyük boşluğun dışında kalan kısım aralıktır. */
export function gelisAraligi(times: string[]): string | null {
  const d = times.map(gununDakikasi).filter((x): x is number => x !== null).sort((a, b) => a - b);
  const first = d[0];
  if (first === undefined) return null;
  let gap = -1;
  let start = first;
  let end = d[d.length - 1] ?? first;
  d.forEach((x, i) => {
    const next = d[i + 1] ?? first + 1440;
    if (next - x > gap) {
      gap = next - x;
      end = x;
      start = next % 1440;
    }
  });
  const hhmm = (m: number) => `${ikiHane(Math.floor(m / 60) % 24)}:${ikiHane(m % 60)}`;
  return `${hhmm(start)} – ${hhmm(end)}`;
}

// Saatin söylenişindeki son sözcüğe göre bulunma eki: birler (bir, iki, üç … dokuz) ve onlar (sıfır, on … elli).
const BIRLER_EKI = ["", "'de", "'de", "'te", "'te", "'te", "'da", "'de", "'de", "'da"];
const ONLAR_EKI = ["'da", "'da", "'de", "'da", "'ta", "'de"];

/** "09:40" → "'ta" (dokuz kırkta), "12:00" → "'de" (on ikide): dakika sıfırsa saat okunur. */
export function bulunmaEki(hhmm: string): string {
  const [h, m] = hhmm.split(":").map(Number);
  const n = m || h || 0;
  if (!Number.isInteger(n) || n < 0) return "'de";
  return (n % 10 ? BIRLER_EKI[n % 10] : ONLAR_EKI[Math.floor(n / 10)]) ?? "'da";
}

export function saatAraligi(seconds: number): string {
  if (seconds % 86400 === 0) return `${seconds / 86400} gün`;
  if (seconds % 3600 === 0) return `${seconds / 3600} saat`;
  return `${Math.round(seconds / 60)} dk`;
}

export interface Degisim {
  yon: "up" | "down" | "flat" | "new";
  metin: string;
}

/** Önceki döneme göre değişim: "▲ %12 (+133)", oran çok büyükse çarpan ("▲ 47×").
 *  `farkBicim` mutlak farkın yazımıdır (ör. TO için yüzde puanı, pozisyon için ondalık); verilmezse tam sayı. */
export function degisim(
  simdi: number | null | undefined,
  onceki: number | null | undefined,
  farkBicim: (n: number) => string = (n) => nf.format(n),
): Degisim | null {
  if (simdi === null || simdi === undefined || onceki === null || onceki === undefined) return null;
  if (onceki === 0) return simdi === 0 ? { yon: "flat", metin: "0" } : { yon: "new", metin: tr.format.newValue };
  const fark = simdi - onceki;
  const oran = fark / onceki;
  if (fark === 0) return { yon: "flat", metin: "%0" };
  const isaret = fark > 0 ? "▲" : "▼";
  const adet = `${fark > 0 ? "+" : "−"}${farkBicim(Math.abs(fark))}`;
  const oranMetin = Math.abs(oran) >= 10 ? `${nf.format(Math.round(simdi / onceki))}×` : `%${nf.format(Math.round(Math.abs(oran) * 100))}`;
  return { yon: fark > 0 ? "up" : "down", metin: `${isaret} ${oranMetin} (${adet})` };
}
