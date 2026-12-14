// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Hareket tercihi.
 *
 * Faz 85: tek "tam / azaltılmış" düğmesi yerine dört kademeli animasyon kalitesi (`localStorage pcc.animasyon`):
 * - `kapali`: hiçbir animasyon ve geçiş yok, ana sayfanın 3B sahnesi hiç kurulmaz (GPU boşta), cam bulanıklığı kapalı.
 * - `performans`: animasyonlar azaltılmış (eski "azaltılmış"), 3B sahne en düşük kademede, cam bulanıklığı kapalı.
 * - `dengeli`: tam hareket, 3B sahne en çok orta kademede (parçacık sayısı ve piksel yoğunluğu sınırlı).
 * - `yuksek`: tam hareket, 3B sahne donanıma göre kendi kademesini seçer (eski "tam").
 *
 * Seçim yapılmadıysa Windows'un "animasyonları göster" ayarına uyulur (kapalıysa `performans`). Eski kayıt
 * (`pcc.hareket`: tam / azaltilmis) okunur ve karşılığına çevrilir; yazarken iki anahtar da yazılır (eski sürüme
 * dönülse de tercih kaybolmaz). Kök öğedeki `data-hareket` (tam/azaltilmis) mevcut CSS kurallarını, `data-kalite`
 * yeni kademeleri yönetir.
 *
 * Sayfa açılışı (0.7.49, üst çubuktaki "Açılış" anahtarı) ayrı bir tercihtir: yalnız sayfaya girerken oynayan eski TV
 * açılışını açar/kapar (`localStorage pcc.sayfa-acilis`, varsayılan açık); diğer animasyonlara dokunmaz. Hareket
 * azaltılmışsa açılış zaten oynamaz.
 */
import { useEffect, useSyncExternalStore } from "react";

type MotionChoice = "tam" | "azaltilmis";
export type Quality = "kapali" | "performans" | "dengeli" | "yuksek";
/** Düşükten yükseğe; ayar ekranı ve menüdeki düğme bu sırayla dolaşır. */
export const QUALITIES: readonly Quality[] = ["kapali", "performans", "dengeli", "yuksek"];
/** 3B sahne kademesi üst sınırı (brainScene `Tier`); `null` = sahne kurulmaz, `undefined` = donanım seçer. */
export type SceneTier = "low" | "medium" | "high";

const STORAGE = "pcc.hareket";
const QUALITY = "pcc.animasyon";
const PAGE_OPEN = "pcc.sayfa-acilis";
const listeners = new Set<() => void>();

function read(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function write(key: string, value: string): void {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // Depolama kapalıysa tercih kalıcı olmaz.
  }
}

// 0.7.48'deki üst çubuk anahtarı "kapali" hareket seviyesi yazıyordu; o anahtar artık yalnız sayfa açılışıdır.
// Kayıtlı "kapali": hareket tama döner, sayfa açılışı kapalı kalır (kullanıcının kapattığı şey).
if (typeof window !== "undefined" && read(STORAGE) === "kapali") {
  write(STORAGE, "tam");
  write(PAGE_OPEN, "kapali");
}

function isQuality(v: string | null): v is Quality {
  return v !== null && (QUALITIES as readonly string[]).includes(v);
}

function readChoice(): MotionChoice | null {
  const v = read(STORAGE);
  return v === "tam" || v === "azaltilmis" ? v : null;
}

/** Kayıtlı kalite; yeni anahtar yoksa eski hareket tercihinin karşılığı. */
function readQuality(): Quality | null {
  const q = read(QUALITY);
  if (isQuality(q)) return q;
  const old = readChoice();
  return old === null ? null : old === "tam" ? "yuksek" : "performans";
}

function systemReduced(): boolean {
  return typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/** Saf karar: seçilmiş kalite, yoksa sistem ayarına göre varsayılan. */
export function resolveQuality(choice: Quality | null, prefersReduced: boolean): Quality {
  return choice ?? (prefersReduced ? "performans" : "yuksek");
}

/** Bu kalitede animasyonlar azaltılmış mı (eski `reduced` bayrağı). */
export function qualityReduced(q: Quality): boolean {
  return q === "kapali" || q === "performans";
}

/** Bu kalitede 3B sahnenin kademe üst sınırı. */
export function sceneTierFor(q: Quality): SceneTier | null | undefined {
  if (q === "kapali") return null;
  if (q === "performans") return "low";
  if (q === "dengeli") return "medium";
  return undefined;
}

/** Kullanıcı bu bilgisayarda bir kademe seçti mi (seçmediyse Windows'un hareket ayarına uyulur). */
export function hasQualityChoice(): boolean {
  return readQuality() !== null;
}

function qualitySnapshot(): Quality {
  return resolveQuality(readQuality(), systemReduced());
}

function snapshot(): boolean {
  return qualityReduced(qualitySnapshot());
}

/** Sayfa açılış animasyonu açık mı (tercih; hareket azaltılmışsa ayrıca oynamaz). */
export function pageOpenEnabled(): boolean {
  return read(PAGE_OPEN) !== "kapali";
}

/** Sayfa açılışı şimdi oynamalı mı: tercih açık ve hareket tam. React dışından da okunur (ilk çizimden önce). */
export function pageOpenActive(): boolean {
  if (typeof window === "undefined") return false;
  return pageOpenEnabled() && !snapshot();
}

function subscribe(cb: () => void): () => void {
  listeners.add(cb);
  const media = typeof window.matchMedia === "function" ? window.matchMedia("(prefers-reduced-motion: reduce)") : null;
  media?.addEventListener("change", cb);
  window.addEventListener("storage", cb);
  return () => {
    listeners.delete(cb);
    media?.removeEventListener("change", cb);
    window.removeEventListener("storage", cb);
  };
}

function notify(): void {
  for (const cb of listeners) cb();
}

export function setQuality(q: Quality): void {
  write(QUALITY, q);
  write(STORAGE, qualityReduced(q) ? "azaltilmis" : "tam");
  notify();
}

export function setPageOpen(on: boolean): void {
  write(PAGE_OPEN, on ? "acik" : "kapali");
  notify();
}

/** Sıradaki kademe (menü altındaki düğme): kapalı → performans → dengeli → yüksek → kapalı. */
export function nextQuality(q: Quality): Quality {
  return QUALITIES[(QUALITIES.indexOf(q) + 1) % QUALITIES.length]!;
}

/** Kök öğe işaretleri: mevcut CSS kuralları `data-hareket`'e, yeni kademeler `data-kalite`'ye bakar. React çizmeden
 * önce de çağrılır (main.tsx): ilk karede animasyon "kapalı" tercihe rağmen başlamasın. */
export function applyMotionAttributes(q: Quality = qualitySnapshot()): void {
  const root = document.documentElement;
  root.dataset.hareket = qualityReduced(q) ? "azaltilmis" : "tam";
  root.dataset.kalite = q;
}

export function useMotion(): { reduced: boolean; quality: Quality; setQuality: (q: Quality) => void; cycle: () => void } {
  const quality = useSyncExternalStore(subscribe, qualitySnapshot, () => "yuksek" as Quality);
  const reduced = qualityReduced(quality);
  useEffect(() => applyMotionAttributes(quality), [quality]);
  return {
    reduced,
    quality,
    setQuality,
    cycle: () => setQuality(nextQuality(quality)),
  };
}

/** Üst çubuktaki "Açılış" anahtarı: yalnız sayfa açılış animasyonu. */
export function usePageOpen(): { on: boolean; set: (on: boolean) => void } {
  const on = useSyncExternalStore(subscribe, pageOpenEnabled, () => true);
  return { on, set: setPageOpen };
}
