// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** İşler, Sistem Durumu ve Denetim Kaydı sayfalarının saf yardımcıları. */
import { describe, expect, it } from "vitest";
import type { AuditEntry, HealthCheck, Job } from "@/api/types";
import { groupByDay, rangeSince } from "./auditUtil";
import { fixLink, groupChecks, tally } from "./healthGroups";
import { fmtDuration, jobSeconds, matchesJob, sortJobs, sortSchedules } from "./jobsUtil";

const job = (id: number, over: Partial<Job> = {}): Job => ({
  id, kind: "crawl.full", title_tr: `İş ${id}`, project_id: null, status: "completed", attempts: 1, max_attempts: 3,
  progress: null, progress_text: null, error: null, created_at: "2026-11-06T08:00:00.000Z",
  started_at: "2026-11-06T08:00:00.000Z", finished_at: "2026-11-06T08:00:10.000Z", run_after: "2026-11-06T08:00:00.000Z",
  priority: 0, ...over,
});

describe("İşler yardımcıları", () => {
  it("süre: başlamamış iş ölçülmemiş (null), biten iş bitiş-başlangıç", () => {
    const now = Date.parse("2026-11-06T09:00:00.000Z");
    expect(jobSeconds(job(1, { started_at: null, finished_at: null, status: "queued" }), now)).toBeNull();
    expect(jobSeconds(job(1), now)).toBe(10);
    expect(fmtDuration(null)).toBe("—");
    expect(fmtDuration(90)).toBe("1 dk 30 sn");
  });

  it("sıralama ve arama (Türkçe büyük/küçük harf)", () => {
    const now = Date.parse("2026-11-06T09:00:00.000Z");
    const list = [job(3), job(2, { status: "failed" }), job(1, { finished_at: "2026-11-06T08:30:00.000Z" })];
    expect(sortJobs(list, "newest", now).map((j) => j.id)).toEqual([3, 2, 1]);
    expect(sortJobs(list, "failedFirst", now).map((j) => j.id)).toEqual([2, 3, 1]);
    expect(sortJobs(list, "longest", now)[0]?.id).toBe(1);
    expect(matchesJob(job(1, { title_tr: "İSTANBUL taraması" }), "istanbul")).toBe(true);
    expect(matchesJob(job(1), "crawl.full")).toBe(true);
    expect(matchesJob(job(1), "yedek")).toBe(false);
  });

  it("planlar: açıklar sıradaki çalışmaya göre, kapalılar ayrı", () => {
    const s = (id: number, enabled: number, next: string | null) =>
      ({ id, title_tr: `P${id}`, enabled, next_run_at: next }) as unknown as Parameters<typeof sortSchedules>[0][number];
    const out = sortSchedules([s(1, 1, "2026-11-07T00:00:00Z"), s(2, 0, null), s(3, 1, "2026-11-06T10:00:00Z")]);
    expect(out.on.map((x) => x.id)).toEqual([3, 1]);
    expect(out.off.map((x) => x.id)).toEqual([2]);
  });
});

describe("Sistem Durumu grupları", () => {
  const c = (key: string, status: HealthCheck["status"]): HealthCheck => ({ key, label_tr: key, status, detail_tr: "" });

  it("sorunlu grup önce; tanınmayan anahtar 'Diğer'de; sayım kurulmamışı sağlıklı saymaz", () => {
    const checks = [c("database", "ok"), c("github", "not_configured"), c("coolify", "error"), c("yeni_motor", "warning")];
    const groups = groupChecks(checks);
    expect(groups.map((g) => g.key)).toEqual(["connections", "other", "core"]);
    expect(groups[0]?.checks.map((x) => x.key)).toEqual(["coolify", "github"]);
    expect(tally(checks)).toEqual({ errors: 1, warnings: 1, ok: 1, off: 1 });
  });

  it("düzeltme bağlantısı yalnız sağlıksız denetimde, Ayarlar alt sayfasına", () => {
    expect(fixLink(c("backup", "ok"))).toBeNull();
    expect(fixLink(c("backup", "warning"))?.to).toBe("/yedekler");
    expect(fixLink(c("claude_cli", "not_configured"))?.to).toBe("/claude");
    expect(fixLink(c("pagespeed", "pending_phase"))).toBeNull();
  });
});

describe("Denetim Kaydı yardımcıları", () => {
  it("'bugün' Türkiye gece yarısından başlar; 7 gün geriye", () => {
    const now = new Date("2026-11-06T22:30:00.000Z"); // Türkiye'de 7 Kasım 01:30
    expect(rangeSince("all", now)).toBeUndefined();
    expect(rangeSince("today", now)).toBe("2026-11-06T21:00:00.000Z");
    expect(rangeSince("7d", now)).toBe("2026-10-30T22:30:00.000Z");
  });

  it("kayıtlar Türkiye gününe göre gruplanır, sıra korunur", () => {
    const e = (id: number, ts: string) => ({ id, ts }) as AuditEntry;
    const days = groupByDay([e(3, "2026-11-06T22:00:00.000Z"), e(2, "2026-11-06T20:00:00.000Z"), e(1, "2026-11-06T08:00:00.000Z")]);
    expect(days.map((d) => [d.day, d.rows.map((r) => r.id)])).toEqual([["2026-11-07", [3]], ["2026-11-06", [2, 1]]]);
  });
});
