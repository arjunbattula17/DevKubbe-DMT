// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Denetim kaydı sayfasının saf yardımcıları (testlerde doğrudan denenir). */
import type { AuditEntry } from "@/api/types";
import { TIME_ZONE } from "@/i18n/lang";

export type Range = "all" | "today" | "7d" | "30d";

const isoDayTr = new Intl.DateTimeFormat("en-CA", { year: "numeric", month: "2-digit", day: "2-digit", timeZone: TIME_ZONE });

/** Seçilen aralığın başlangıcı (UTC ISO; çekirdekteki `ts` ile aynı biçim). "Bugün" Türkiye takvim günüdür (UTC+3). */
export function rangeSince(range: Range, now: Date = new Date()): string | undefined {
  if (range === "all") return undefined;
  if (range === "today") return new Date(`${isoDayTr.format(now)}T00:00:00+03:00`).toISOString();
  const days = range === "7d" ? 7 : 30;
  return new Date(now.getTime() - days * 86400000).toISOString();
}

/** Kayıtlar Türkiye takvim gününe göre gruplanır; sıra korunur (en yeni üstte). */
export function groupByDay(rows: AuditEntry[]): { day: string; rows: AuditEntry[] }[] {
  const out: { day: string; rows: AuditEntry[] }[] = [];
  for (const r of rows) {
    const d = new Date(r.ts);
    const day = Number.isNaN(d.getTime()) ? "" : isoDayTr.format(d);
    const last = out[out.length - 1];
    if (last && last.day === day) last.rows.push(r);
    else out.push({ day, rows: [r] });
  }
  return out;
}
