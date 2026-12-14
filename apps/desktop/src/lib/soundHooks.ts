// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Ses tetikleyicilerinin ortak parçaları (Faz 64): sessiz saat ayarını ses motoruna aktarma ve "ilk yüklemeden
 * sonra gelen yeni öğe" algılama.
 */
import { useEffect, useRef } from "react";
import { useSettings } from "@/api/hooks";
import { setQuietHours } from "./sounds";

/** Çekirdekteki sessiz saatleri (`notifications.quiet_*`) ses motoruna bildirir. Ayar okunamazsa (ör. yetki,
 * bağlantı yok) motor yalnız yerel tercihlere göre çalar. */
export function useSoundQuietHours(): void {
  const s = useSettings().data;
  const enabled = s?.["notifications.quiet_enabled"];
  const start = s?.["notifications.quiet_start"];
  const end = s?.["notifications.quiet_end"];
  useEffect(() => {
    if (enabled === undefined) return;
    setQuietHours({ enabled: Boolean(enabled), start: String(start ?? ""), end: String(end ?? "") });
  }, [enabled, start, end]);
}

/**
 * `items` ilk kez yüklendiğinde en büyük kimlik taban olur (eski kayıtlar ses çalmaz). Sonraki her yenilemede
 * tabandan büyük kimlikli öğeler varsa `onNew` bir kez bu öğelerle çağrılır ve taban ilerler: aynı öğe iki kez
 * bildirilmez.
 */
export function useNewItems<T>(items: readonly T[] | undefined, idOf: (item: T) => number, onNew: (fresh: T[]) => void): void {
  const base = useRef<number | null>(null);
  const cb = useRef(onNew);
  const id = useRef(idOf);
  useEffect(() => {
    cb.current = onNew;
    id.current = idOf;
  });
  useEffect(() => {
    if (!items) return;
    const max = items.reduce((m, it) => Math.max(m, id.current(it)), 0);
    if (base.current === null) {
      base.current = max;
      return;
    }
    const floor = base.current;
    const fresh = items.filter((it) => id.current(it) > floor);
    if (max > floor) base.current = max;
    if (fresh.length) cb.current(fresh);
  }, [items]);
}

/** Bildirim listesini olay akışına ek olarak düşük sıklıkta yeniden ister (akış koparsa ses gecikmesin). */
export function usePoll(refetch: () => unknown, ms = 60_000): void {
  const fn = useRef(refetch);
  useEffect(() => {
    fn.current = refetch;
  });
  useEffect(() => {
    const t = window.setInterval(() => void fn.current(), ms);
    return () => window.clearInterval(t);
  }, [ms]);
}
