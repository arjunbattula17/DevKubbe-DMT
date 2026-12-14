// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Gelen Mesajlar zili (Faz 64): sitelerden yeni mesaj gelince, kullanıcı hangi sayfada olursa olsun telefon zili
 * çalar. Ana pencerenin Layout'una bağlanır (widget penceresinde çalışmaz; aynı mesaj iki pencerede çalmasın).
 *
 * Tetikleyici çekirdeğin `inbox.new` bildirimidir: yalnız gerçekten yeni eklenen ve "yeni" durumundaki mesajlar
 * için açılır; bir sitenin ilk eşitlemesi (eski mesajların içe alınması) bildirim açmaz, dolayısıyla zil de
 * çalmaz. Bildirim listesi olay akışıyla anında, ayrıca 60 sn'de bir tazelenir. Sayfa açıldığında listede olan
 * bildirimler çalmaz; her yeni bildirim bir kez çalar.
 */
import { useCallback } from "react";
import { useNotifications } from "@/api/hooks";
import type { NotificationItem } from "@/api/types";
import { useNewItems, usePoll, useSoundQuietHours } from "@/lib/soundHooks";
import { playEventSound } from "@/lib/sounds";

export const INBOX_RING_KINDS = new Set(["inbox.new"]);

export function useInboxRinger(): void {
  useSoundQuietHours();
  const notes = useNotifications();
  usePoll(() => notes.data && notes.refetch({ cancelRefetch: false }));
  const onNew = useCallback((fresh: NotificationItem[]) => {
    if (fresh.some((n) => INBOX_RING_KINDS.has(n.kind))) playEventSound("inbox", "ring");
  }, []);
  useNewItems(notes.data?.items, (n) => n.id, onNew);
}
