// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Bildirim sesleri (Faz 66): çekirdekten yeni bildirim gelince türüne göre ses çalar. Ana pencerenin Layout'una
 * bağlanır. Kurallar `useAppNotificationSound` ile aynı: sayfa açıldığında listede olan bildirimler çalmaz, aynı
 * yenilemede gelen birden çok bildirim tek ses çalar (en acil olanı), ana anahtar / olay anahtarı / sessiz saat
 * uyulur (`playEventSound`). Uygulama (`appstore.*`) ve gelen mesaj (`inbox.*`) bildirimlerinin kendi sesi vardır,
 * burada çalınmaz.
 */
import { useCallback } from "react";
import { useNotifications } from "@/api/hooks";
import type { NotificationItem } from "@/api/types";
import { useNewItems } from "@/lib/soundHooks";
import { playEventSound, type SoundEvent, type SoundName } from "@/lib/sounds";

export interface SoundRule { event: SoundEvent; sound: SoundName }

/** Bildirim türü → olay + ses. Listede olmayan tür ses çalmaz (gürültü olmasın: ör. günlük özet, iş hatası).
 * Kontrol Takvimi ve Kontrol Kuyruğu bildirimleri akışa hiç gelmez (çekirdek `FEED_HIDDEN_KINDS`). */
const RULES: Record<string, SoundRule> = {
  "site.alert": { event: "siteAlert", sound: "siren" },
  "coolify.app_down": { event: "siteAlert", sound: "siren" },
  "coolify.server_error": { event: "siteAlert", sound: "alert" },
  "findings.critical": { event: "siteAlert", sound: "alert" },
  "site.alert.resolved": { event: "siteAlert", sound: "complete" },
  "coolify.app_up": { event: "siteAlert", sound: "complete" },
  "coolify.server_ok": { event: "siteAlert", sound: "complete" },
  "coolify.deploy_ok": { event: "deploy", sound: "launch" },
  "coolify.deploy_failed": { event: "deploy", sound: "alert" },
  "claude.fix_done": { event: "claude", sound: "complete" },
  "claude.inspect_changed": { event: "claude", sound: "complete" },
  "claude.fix_no_changes": { event: "claude", sound: "ping" },
  "claude.fix_failed": { event: "claude", sound: "alert" },
  "task.assigned": { event: "tasks", sound: "ping" },
  "task.mention": { event: "tasks", sound: "ping" },
  "task.comment": { event: "tasks", sound: "ping" },
  "radar.hot": { event: "radar", sound: "ping" },
  // Faz 80: Büyüme Deneyleri (Claude oturumunun kendi bildirimi akışa girmez, yerine bunlar gelir).
  "growth.ready": { event: "claude", sound: "complete" },
  "growth.win": { event: "claude", sound: "complete" },
  "growth.harm": { event: "claude", sound: "alert" },
  "growth.revert_failed": { event: "claude", sound: "alert" },
  "growth.lost": { event: "claude", sound: "ping" },
};

/** Aynı anda birden çok bildirimde çalınacak ses: en acil olan (siren > uyarı > fırlatma > tamamlandı > ding > sinyal). */
const URGENCY: SoundName[] = ["siren", "alert", "launch", "complete", "notify", "ping"];

export function soundRuleFor(n: Pick<NotificationItem, "kind">): SoundRule | null {
  return RULES[n.kind] ?? null;
}

/** Yeni bildirimlerden çalınacak tek kuralı seçer; kapalı olay anahtarları `playEventSound`'da elenir. */
export function pickSound(fresh: Pick<NotificationItem, "kind">[]): SoundRule | null {
  const rules = fresh.map(soundRuleFor).filter((r): r is SoundRule => r !== null);
  if (!rules.length) return null;
  return [...rules].sort((a, b) => URGENCY.indexOf(a.sound) - URGENCY.indexOf(b.sound))[0] ?? null;
}

export function useNotificationSounds(): void {
  const notes = useNotifications();
  const onNew = useCallback((fresh: NotificationItem[]) => {
    const rule = pickSound(fresh);
    if (rule) playEventSound(rule.event, rule.sound);
  }, []);
  useNewItems(notes.data?.items, (n) => n.id, onNew);
}
