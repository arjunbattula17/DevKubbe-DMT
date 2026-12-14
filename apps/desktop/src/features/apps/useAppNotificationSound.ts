// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Uygulamalar bildirim sesi (Faz 64): Play Console / App Store ile ilgili yeni bildirim (`appstore.*`: inceleme
 * ve yayın durumu, yeni mağaza yorumu, politika sorunu, Play Console girişi) gelince ses çalar. Bilgi/başarı
 * bildiriminde yumuşak "ding" (`notify`), uyarı/hata/kritik bildiriminde pes uyarı tonu (`alert`). Ana pencerenin
 * Layout'una bağlanır. Sayfa açıldığında listede olan bildirimler çalmaz; aynı anda gelen birden çok bildirim
 * tek ses çalar.
 */
import { useCallback } from "react";
import { useNotifications } from "@/api/hooks";
import type { NotificationItem } from "@/api/types";
import { useNewItems, usePoll, useSoundQuietHours } from "@/lib/soundHooks";
import { playEventSound } from "@/lib/sounds";

export const isAppNotification = (n: Pick<NotificationItem, "kind">) => n.kind.startsWith("appstore.");
const SERIOUS = new Set<NotificationItem["severity"]>(["warning", "error", "critical"]);

export function useAppNotificationSound(): void {
  useSoundQuietHours();
  const notes = useNotifications();
  usePoll(() => notes.data && notes.refetch({ cancelRefetch: false }));
  const onNew = useCallback((fresh: NotificationItem[]) => {
    const apps = fresh.filter(isAppNotification);
    if (!apps.length) return;
    playEventSound("apps", apps.some((n) => SERIOUS.has(n.severity)) ? "alert" : "notify");
  }, []);
  useNewItems(notes.data?.items, (n) => n.id, onNew);
}
