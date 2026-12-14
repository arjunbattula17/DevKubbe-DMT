// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Site Kontrolleri özet kartları: taranmamış proje sorunsuz sayılmaz (kural 6); eşikler tablodakiyle aynı. */
import { describe, expect, it } from "vitest";
import { geoSummary, performanceSummary, securitySummary, uiTestSummary } from "./checks";

const base = (id: number) => ({ project_id: id, name: `P${id}`, domain: null });

describe("Site Kontrolleri özeti", () => {
  it("güvenlik: taranmamış proje sayılmaz; günlük SSL kontrolündeki yakın bitiş sorun sayılır", () => {
    const s = securitySummary([
      { ...base(1), scanned_at: null },
      { ...base(2), scanned_at: null, tls_daily_checked_at: "2026-11-06T08:00:00Z", tls_daily_days: 12 },
      { ...base(3), scanned_at: "2026-11-05T02:00:00Z", headers_missing: 0, cookies_weak: 0, cors_reflected: 0, exposed: 0, tls_min_days: 60 },
    ]);
    expect(s).toEqual({ projects: 3, scanned: 2, withIssues: 1, last: "2026-11-06T08:00:00Z" });
  });

  it("performans: Core Web Vitals eşiğini aşan proje sorunlu, ölçülmeyen hiç sayılmaz", () => {
    const s = performanceSummary([
      { ...base(1), pages: 3, measured: 3, last_measured_at: "2026-11-01T00:00:00Z", worst_lcp_ms: 3100, worst_inp_ms: 90, worst_cls: 0.02 },
      { ...base(2), pages: 3, measured: 0, last_measured_at: null, worst_lcp_ms: null, worst_inp_ms: null, worst_cls: null },
    ]);
    expect(s.withIssues).toBe(1);
    expect(s.scanned).toBe(1);
  });

  it("GEO ve UI testleri: engellenen bot ve başarısız test sorundur", () => {
    expect(geoSummary([{ ...base(1), scanned_at: "2026-11-01T00:00:00Z", robots_blocked: 1, probe_blocked: 0 }]).withIssues).toBe(1);
    const ui = uiTestSummary([
      { ...base(1), run_at: "2026-11-01T00:00:00Z", status: "done", failed: 0, overflow: 0, contrast_issues: 0, console_errors: 0, coverage_total: 4, coverage_approved_pct: 100, coverage_stale: 0 },
    ]);
    expect(ui).toEqual({ projects: 1, scanned: 1, withIssues: 0, last: "2026-11-01T00:00:00Z" });
  });
});
