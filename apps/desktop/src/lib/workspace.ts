// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Çalışma alanı tercihleri (Faz 85): bu bilgisayarda (`localStorage`) tutulan, kişiye özel gezinme kolaylıkları.
 * - Sabitlenenler (`pcc.sabitlenenler`): menünün en üstünde ve komut merkezinde duran sayfalar.
 * - Son kullanılanlar (`pcc.son-kullanilanlar`): son açılan sayfalar, en yenisi başta.
 * - Dar menü (`pcc.menu.dar`): sol menü yalnız simgelerle (Ctrl+B).
 * - Tek harfli kısayollar (`pcc.kisayol.tek-harf`, varsayılan açık): "?" ve "G sonra harf" (WCAG 2.1.4: kapatılabilir).
 * - Oturumu geri yükle (`pcc.oturum.geri-yukle`, varsayılan açık) ve son sayfa (`pcc.oturum.son-sayfa`): uygulama
 *   yeniden açılınca kalınan sayfadan devam edilir.
 *
 * Kapsam: sabitlenenler ve son kullanılanlar bağlı olunan çekirdeğe ve (sunucuda) kullanıcıya göre ayrı tutulur
 * (`setWorkspaceScope`): yerelde sabitlenen "/projeler/12" sunucudaki başka bir 12 numaralı projeyi göstermesin. Yerel
 * masaüstünde kapsam boştur (anahtarlar ek almaz).
 *
 * Hiçbiri sunucuya gitmez ve güvenilir kayıt değildir: depolama kapalıysa (gizli pencere, silinmiş site verisi)
 * varsayılanlarla çalışılır. Adres yalnız uygulama içi yoldur ("/…"); dış adres saklanmaz, geri yüklenmez.
 */
import { useSyncExternalStore } from "react";

const PINS = "pcc.sabitlenenler";
const RECENT = "pcc.son-kullanilanlar";
const NARROW = "pcc.menu.dar";
const SINGLE_KEY = "pcc.kisayol.tek-harf";
const RESTORE = "pcc.oturum.geri-yukle";
const LAST = "pcc.oturum.son-sayfa";

export const MAX_PINS = 12;
export const MAX_RECENT = 8;

const listeners = new Set<() => void>();
let scope = "";

function read(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function write(key: string, value: string | null): void {
  try {
    if (value === null) window.localStorage.removeItem(key);
    else window.localStorage.setItem(key, value);
  } catch {
    // Depolama kapalıysa tercih yalnız bu oturumda geçerli kalır.
  }
}

/** Kapsamlı anahtar: yerelde (kapsam boş) temel ad, sunucuda "ad:sunucu:kullanıcı". */
const scoped = (key: string) => (scope ? `${key}:${scope}` : key);

function parseList(raw: string | null): string[] {
  try {
    const v: unknown = raw === null ? [] : JSON.parse(raw);
    return Array.isArray(v) ? v.filter((x): x is string => typeof x === "string" && isAppPath(x)) : [];
  } catch {
    return [];
  }
}

/** Uygulama içi yol mu ("/…", "//" ile başlayan dış adres değil, widget sayfası değil). */
export function isAppPath(href: string): boolean {
  return href.startsWith("/") && !href.startsWith("//") && !href.startsWith("/widget") && href.length < 300;
}

/** Saf: listeye en başa ekler, tekrarı kaldırır, sınırı uygular. */
export function pushRecent(list: readonly string[], href: string, max = MAX_RECENT): string[] {
  return [href, ...list.filter((h) => h !== href)].slice(0, max);
}

/** Saf: sabitliyse kaldırır, değilse sona ekler (sınır dolmuşsa eklemez). */
export function togglePin(list: readonly string[], href: string, max = MAX_PINS): string[] {
  if (list.includes(href)) return list.filter((h) => h !== href);
  return list.length >= max ? [...list] : [...list, href];
}

/** Saf: açılışta gidilecek yol. Adres boşsa (ana sayfa) ve geri yükleme açıksa kaydedilen son sayfa; aksi hâlde yok.
 * Bağlantıyla / tepsi menüsüyle belirli bir sayfa açılıyorsa (adres dolu) ona dokunulmaz. */
export function initialRoute(hash: string, restore: boolean, last: string | null): string | null {
  if (!restore || !last || !isAppPath(last) || last === "/") return null;
  return hash === "" || hash === "#" || hash === "#/" ? last : null;
}

// --- anlık görüntü ------------------------------------------------------------------------------------------------
// useSyncExternalStore aynı nesneyi istemeli: ham kayıt değişmedikçe aynı nesne, değişmeyen alanlar aynı dizi döner.

export interface WorkspaceState {
  pins: string[];
  recent: string[];
  narrow: boolean;
  singleKey: boolean;
  restore: boolean;
}

let cache: { raw: string[]; snap: WorkspaceState } | null = null;

function snapshot(): WorkspaceState {
  const raw = [read(scoped(PINS)) ?? "", read(scoped(RECENT)) ?? "", read(NARROW) ?? "", read(SINGLE_KEY) ?? "", read(RESTORE) ?? ""];
  if (cache && raw.every((v, i) => v === cache!.raw[i])) return cache.snap;
  const prev = cache;
  const same = (i: number) => prev !== null && prev.raw[i] === raw[i];
  cache = {
    raw,
    snap: {
      pins: same(0) ? prev!.snap.pins : parseList(raw[0] || null),
      recent: same(1) ? prev!.snap.recent : parseList(raw[1] || null),
      narrow: raw[2] === "1",
      singleKey: raw[3] !== "0",
      restore: raw[4] !== "0",
    },
  };
  return cache.snap;
}

function notify(): void {
  for (const cb of listeners) cb();
}

function subscribe(cb: () => void): () => void {
  listeners.add(cb);
  const onStorage = (e: StorageEvent) => {
    if (e.key === null || e.key.startsWith("pcc.")) cb();
  };
  window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(cb);
    window.removeEventListener("storage", onStorage);
  };
}

// --- yazanlar ----------------------------------------------------------------------------------------------------------

/** Bağlı çekirdek ve kullanıcıya göre kapsam (Layout ayarlar). Yerel masaüstünde boş. */
export function setWorkspaceScope(next: string): void {
  if (next === scope) return;
  scope = next;
  notify();
}

/** Ziyaret: son sayfa tam adresle (geri yükleme), son kullanılanlar `key` ile (sekme/ayrıntı türevleri tek kayıt;
 * `null` ise listeye yazılmaz — yönlendirme adresleri, çözülemeyen sayfalar). */
export function recordVisit(href: string, key: string | null = href): void {
  if (!isAppPath(href)) return;
  // Son sayfa kapsamsızdır: açılışta (boot.ts) bağlantı henüz bilinmez; hangi kipte kalındıysa o sayfa açılır.
  write(LAST, href);
  if (key === null || !isAppPath(key)) return;
  const cur = snapshot().recent;
  if (cur[0] === key) return;
  write(scoped(RECENT), JSON.stringify(pushRecent(cur, key)));
  notify();
}

export function setPinned(href: string, on: boolean): void {
  if (!isAppPath(href)) return;
  const cur = snapshot().pins;
  if (cur.includes(href) === on) return;
  write(scoped(PINS), JSON.stringify(togglePin(cur, href)));
  notify();
}

export function clearRecent(): void {
  write(scoped(RECENT), null);
  notify();
}

export function setNarrow(on: boolean): void {
  write(NARROW, on ? "1" : "0");
  notify();
}

export function setSingleKey(on: boolean): void {
  write(SINGLE_KEY, on ? "1" : "0");
  notify();
}

export function setRestore(on: boolean): void {
  write(RESTORE, on ? "1" : "0");
  notify();
}

/** Anlık değer (abone olmadan; tuş işleyicileri gibi olay anında okuyanlar için). */
export function workspaceNow(): WorkspaceState {
  return snapshot();
}

/** Açılışta kalınan sayfaya dönülecekse o yol (boot.ts, yönlendirici kurulmadan önce). */
export function restoreTarget(hash: string): string | null {
  return initialRoute(hash, snapshot().restore, read(LAST));
}

/** Tek alan seçen kanca: yalnız o alan değişince yeniden çizer (ör. dar menü durumu). */
export function useWorkspaceValue<K extends keyof WorkspaceState>(key: K): WorkspaceState[K] {
  return useSyncExternalStore(subscribe, () => snapshot()[key], () => snapshot()[key]);
}

export function useWorkspace(): WorkspaceState & {
  isPinned: (href: string) => boolean;
  togglePinned: (href: string) => void;
  setNarrow: (on: boolean) => void;
  setSingleKey: (on: boolean) => void;
  setRestore: (on: boolean) => void;
  clearRecent: () => void;
} {
  const s = useSyncExternalStore(subscribe, snapshot, snapshot);
  return {
    ...s,
    isPinned: (href) => s.pins.includes(href),
    togglePinned: (href) => setPinned(href, !s.pins.includes(href)),
    setNarrow,
    setSingleKey,
    setRestore,
    clearRecent,
  };
}
