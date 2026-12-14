// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Arka Plan İşleri: süre/kalan zaman yazımı, süzme ve sıralama (saf fonksiyonlar; testte doğrudan denenir). */
import type { Job, Schedule } from "@/api/types";
import { tr } from "@/i18n/tr";
import { LOCALE } from "@/i18n/lang";

const t = tr.jobs;

export type JobSort = "newest" | "longest" | "failedFirst";

export const ACTIVE = new Set(["running", "queued", "retrying"]);
const FAILED = new Set(["failed", "interrupted"]);

const ms = (iso: string | null | undefined) => (iso ? new Date(iso).getTime() : Number.NaN);

/** Çalışma süresi (sn): başlamamış iş için null; süren iş için şu ana kadar geçen. */
export function jobSeconds(job: Pick<Job, "started_at" | "finished_at">, now = Date.now()): number | null {
  const start = ms(job.started_at);
  if (Number.isNaN(start)) return null;
  const end = job.finished_at ? ms(job.finished_at) : now;
  return Number.isNaN(end) ? null : Math.max(0, (end - start) / 1000);
}

export function fmtDuration(seconds: number | null): string {
  if (seconds === null) return tr.common.dash;
  if (seconds < 1) return t.lessThanSecond;
  const s = Math.round(seconds);
  if (s < 60) return t.secondsShort(s);
  if (s < 3600) return t.minutesShort(Math.floor(s / 60), s % 60);
  return t.hoursShort(Math.floor(s / 3600), Math.floor((s % 3600) / 60));
}

/** Gelecekteki zamana kalan süre: "12 dk sonra", "3 saat sonra"; geçmişse "Sırası geldi". */
export function untilText(iso: string | null | undefined, now = Date.now()): string {
  const at = ms(iso);
  if (Number.isNaN(at)) return tr.common.dash;
  const sec = (at - now) / 1000;
  if (sec <= 60) return t.dueNow;
  if (sec < 3600) return t.inMinutes(Math.round(sec / 60));
  if (sec < 86400) return t.inHours(Math.round(sec / 3600));
  return t.inDays(Math.round(sec / 86400));
}

/** Başlık ya da iş türü içinde arama (Türkçe büyük/küçük harf duyarsız). */
export function matchesJob(job: Pick<Job, "title_tr" | "kind">, query: string): boolean {
  const q = query.trim().toLocaleLowerCase("tr");
  if (!q) return true;
  return job.title_tr.toLocaleLowerCase("tr").includes(q) || job.kind.toLocaleLowerCase("tr").includes(q);
}

export function sortJobs<T extends Job>(jobs: T[], sort: JobSort, now = Date.now()): T[] {
  const out = [...jobs];
  const newest = (a: T, b: T) => b.id - a.id;
  if (sort === "longest") out.sort((a, b) => (jobSeconds(b, now) ?? -1) - (jobSeconds(a, now) ?? -1) || newest(a, b));
  else if (sort === "failedFirst") out.sort((a, b) => Number(FAILED.has(b.status)) - Number(FAILED.has(a.status)) || newest(a, b));
  else out.sort(newest);
  return out;
}

/** Çalışanlar önce (en eski başlayan üstte), sonra yeniden denenecekler, sonra kuyruk (sırası en yakın olan üstte). */
export function sortActive<T extends Job>(jobs: T[]): T[] {
  const rank: Record<string, number> = { running: 0, retrying: 1, queued: 2 };
  const key = (j: T) => (j.status === "running" ? ms(j.started_at) : ms(j.run_after)) || 0;
  return [...jobs].sort((a, b) => (rank[a.status] ?? 3) - (rank[b.status] ?? 3) || key(a) - key(b) || a.id - b.id);
}

/** Açık planlar sıradaki çalışma zamanına göre, kapalılar sonda (ada göre). */
export function sortSchedules(list: Schedule[]): { on: Schedule[]; off: Schedule[] } {
  const on = list.filter((s) => s.enabled).sort((a, b) => ms(a.next_run_at) - ms(b.next_run_at) || a.title_tr.localeCompare(b.title_tr, LOCALE));
  const off = list.filter((s) => !s.enabled).sort((a, b) => a.title_tr.localeCompare(b.title_tr, LOCALE));
  return { on, off };
}
