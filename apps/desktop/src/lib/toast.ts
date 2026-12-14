// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Ortak işlem bildirimi (2026-12-10): sağ üstte kısa süre görünen "kaydedildi / başarısız + tekrar dene" kartları.
 * React'siz küçük depo: herhangi bir yerden `toast.error(...)` çağrılır, `Toaster` bileşeni abone olur.
 * Kalıcı bildirimler (çekirdekten gelen) zil panelindedir; bu yalnız arayüzde yapılan işlemin sonucudur.
 */
import { useSyncExternalStore } from "react";

export type ToastTone = "ok" | "bad" | "info";

export interface Toast {
  id: number;
  tone: ToastTone;
  title: string;
  detail?: string;
  /** "Tekrar dene" gibi tek eylem; tıklanınca kart kapanır. */
  action?: { label: string; run: () => void };
}

/** Aynı anda en çok bu kadar kart; fazlası en eskiyi düşürür. */
export const MAX_TOASTS = 4;
/** Görünme süresi (ms): hata okunabilsin diye daha uzun. */
export const TOAST_MS: Record<ToastTone, number> = { ok: 3500, info: 5000, bad: 9000 };

let items: Toast[] = [];
let nextId = 1;
const listeners = new Set<() => void>();
const timers = new Map<number, ReturnType<typeof setTimeout>>();

function emit() {
  for (const l of listeners) l();
}

export function dismissToast(id: number): void {
  const t = timers.get(id);
  if (t) clearTimeout(t);
  timers.delete(id);
  const next = items.filter((i) => i.id !== id);
  if (next.length === items.length) return;
  items = next;
  emit();
}

export function pushToast(input: Omit<Toast, "id">): number {
  // Aynı başlık + ayrıntı zaten görünüyorsa yenisi eklenmez (art arda aynı hata yığılmasın); süresi tazelenir.
  const same = items.find((i) => i.title === input.title && i.detail === input.detail && i.tone === input.tone);
  const id = same?.id ?? nextId++;
  if (!same) {
    items = [...items, { ...input, id }].slice(-MAX_TOASTS);
    for (const k of [...timers.keys()]) if (!items.some((i) => i.id === k)) dismissToast(k);
    emit();
  }
  const old = timers.get(id);
  if (old) clearTimeout(old);
  timers.set(id, setTimeout(() => dismissToast(id), TOAST_MS[input.tone]));
  return id;
}

export const toast = {
  ok: (title: string, detail?: string) => pushToast({ tone: "ok", title, detail }),
  info: (title: string, detail?: string) => pushToast({ tone: "info", title, detail }),
  error: (title: string, detail?: string, action?: Toast["action"]) => pushToast({ tone: "bad", title, detail, action }),
};

function subscribe(l: () => void) {
  listeners.add(l);
  return () => {
    listeners.delete(l);
  };
}

export function useToasts(): Toast[] {
  return useSyncExternalStore(subscribe, () => items, () => items);
}

/** Testler için: depoyu ve zamanlayıcıları sıfırlar. */
export function resetToasts(): void {
  for (const t of timers.values()) clearTimeout(t);
  timers.clear();
  items = [];
  emit();
}
