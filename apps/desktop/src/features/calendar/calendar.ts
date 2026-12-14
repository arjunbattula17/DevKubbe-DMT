// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Kontrol Takvimi yardımcıları (saf fonksiyonlar). Grup ve "bugün" çekirdekten gelir (Türkiye takvim günü). */
import type { CalendarGroup, CalendarItem, CalendarOwner } from "@/api/types";

export const GROUP_ORDER: CalendarGroup[] = ["overdue", "today", "week", "later", "conditional", "closed"];

/** Maddeyi kim yapar (çekirdekteki `owner_of` ile aynı kural; eski çekirdek alanı göndermezse). */
export function ownerOf(it: CalendarItem): CalendarOwner {
  if (it.owner) return it.owner;
  if (it.claude_waiting || (it.user_step && it.mode !== "panel")) return "kullanici";
  if (it.mode !== "yok") return "claude";
  return it.kind === "olcum" ? "olcum" : "kullanici";
}

/** Kullanıcının yapacağı adım: dosyadaki sade cümle, yoksa Claude'un "senin işin" notu. */
export function userStep(it: CalendarItem): string | null {
  return it.user_step ?? (it.claude_waiting ? it.claude_note : null);
}

export function groupItems(items: CalendarItem[]): Record<CalendarGroup, CalendarItem[]> {
  const out = Object.fromEntries(GROUP_ORDER.map((g) => [g, [] as CalendarItem[]])) as Record<CalendarGroup, CalendarItem[]>;
  for (const it of items) out[it.group].push(it);
  out.closed.sort((a, b) => (b.override_at ?? b.updated_at).localeCompare(a.override_at ?? a.updated_at));
  return out;
}

/** 'YYYY-MM' ayının pazartesiden başlayan haftaları; ay dışındaki günler null. */
export function monthGrid(month: string): (string | null)[][] {
  const y = Number(month.slice(0, 4));
  const m = Number(month.slice(5, 7));
  const first = new Date(Date.UTC(y, m - 1, 1));
  const days = new Date(Date.UTC(y, m, 0)).getUTCDate();
  const lead = (first.getUTCDay() + 6) % 7;
  const cells: (string | null)[] = Array.from({ length: lead }, () => null);
  for (let d = 1; d <= days; d++) cells.push(`${month}-${String(d).padStart(2, "0")}`);
  while (cells.length % 7) cells.push(null);
  const weeks: (string | null)[][] = [];
  for (let i = 0; i < cells.length; i += 7) weeks.push(cells.slice(i, i + 7));
  return weeks;
}

export function shiftMonth(month: string, delta: number): string {
  const y = Number(month.slice(0, 4));
  const m = Number(month.slice(5, 7));
  const d = new Date(Date.UTC(y, m - 1 + delta, 1));
  return `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, "0")}`;
}

/** Bir günün maddeleri: geçerli tarih o gün olanlar ve son tarihe kadar süren penceresi o günü kapsayanlar. */
export function itemsOnDay(items: CalendarItem[], day: string): CalendarItem[] {
  return items.filter((it) => it.due !== null && (it.due === day || (it.deadline !== null && it.due < day && day <= it.deadline)));
}

export function addDays(day: string, n: number): string {
  const d = new Date(`${day}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}
