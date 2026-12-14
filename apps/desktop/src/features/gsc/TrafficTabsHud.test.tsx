// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Trafik sekmelerinin HUD parçaları: huni resmî sayıdan (yoksa bilinen adreslerden) çizilir, denetlenmeyen pay ayrı
 * yazılır, ölçüm yoksa çizilmez; bildirim nabzı yalnız son 14 günü sayar; geliş saati kayıt yoksa çizilmez. */
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { TrafficArrival, TrafficEvent, TrafficIndexOverview } from "@/api/types";
import { arrivalBand, ArrivalClock, EventPulse, IndexFunnel, minuteOfDay, pulseBuckets } from "./TrafficTabsHud";

afterEach(cleanup);

const totals = { total: 100, inspected: 90, indexed: 70, not_indexed: 18, unknown: 2, pending: 10, added7: 0, dropped7: 0 };
const index = (over: Partial<TrafficIndexOverview>) =>
  ({ engine: "all", engines: ["google"], sites: [], totals, sitemap_totals: null, engine_totals: {}, submit: {}, ...over }) as unknown as TrafficIndexOverview;

const ev = (id: number, ts: string, severity: TrafficEvent["severity"], read = false): TrafficEvent => ({
  id, ts, severity, project_id: null, project_name: null, kind: "x", title_tr: "t", body_tr: null, read_at: read ? ts : null, engine: "google", imported: false,
});

describe("IndexFunnel", () => {
  it("resmî sitemap sayısı varsa onu kullanır; denetlenmeyen ve Google'ın bilmediği ayrı yazılır", () => {
    render(<IndexFunnel d={index({ sitemap_totals: { total: 80, inspected: 72, indexed: 70, unknown: 2, sites: 1, last_inspected_at: null } })} />);
    expect(screen.getByText("Dizinde · 70 · %87,5")).toBeTruthy();
    expect(screen.getByText("8 denetlenmedi")).toBeTruthy();
    expect(screen.getByText("2 Google bilmiyor")).toBeTruthy();
    expect(screen.queryByText(/dizinde değil$/), "dizinde değil sayısı 0 ise yazılmaz").toBeNull();
  });

  it("hiç denetim yoksa ya da Google bağlı değilse çizilmez", () => {
    const { container, rerender } = render(<IndexFunnel d={index({ totals: { ...totals, inspected: 0 } })} />);
    expect(container.querySelector(".trf-funnel")).toBeNull();
    rerender(<IndexFunnel d={index({ engines: ["bing"] })} />);
    expect(container.querySelector(".trf-funnel")).toBeNull();
  });
});

describe("EventPulse", () => {
  it("yalnız son 14 günü önem derecesine göre sayar; okunmamış başlıkta", () => {
    const now = new Date("2026-11-09T12:00:00Z");
    const list = [ev(1, "2026-11-09T08:00:00Z", "critical"), ev(2, "2026-11-08T08:00:00Z", "info", true), ev(3, "2026-10-01T08:00:00Z", "warning")];
    const b = pulseBuckets(list, now);
    expect(b[13]).toMatchObject({ bad: 1, warn: 0, ok: 0 });
    expect(b[12]).toMatchObject({ ok: 1 });
    expect(b.reduce((a, x) => a + x.bad + x.warn + x.ok, 0)).toBe(2);
    render(<EventPulse events={list} now={now} />);
    expect(screen.getByText("Son 14 gün · 2 bildirim · 2 okunmamış")).toBeTruthy();
  });
});

describe("ArrivalClock", () => {
  const arr = (id: number, detected_at: string): TrafficArrival =>
    ({ id, engine: "google", date: "2026-11-08", previous_date: null, detected_at, previous_check_at: null, source: "pcc" }) as TrafficArrival;

  it("Türkiye saatine göre nokta ve olağan aralık; gece yarısını aşan aralık doğru", () => {
    expect(minuteOfDay("2026-11-08T21:30:00Z")).toBe(30); // 00:30 TR
    expect(arrivalBand([23 * 60, 30, 60])).toEqual({ start: 23 * 60, end: 60 });
    const { container } = render(<ArrivalClock items={[arr(1, "2026-11-08T07:00:00Z"), arr(2, "2026-11-07T08:00:00Z")]} engines={["google"]} />);
    expect(screen.getByText("Google · 2 geliş")).toBeTruthy();
    expect(screen.getByRole("img", { name: "Google: veri genelde 10:00 – 11:00 arasında geliyor" })).toBeTruthy();
    expect(container.querySelectorAll(".trf-clock-dot")).toHaveLength(2);
  });

  it("kayıt yoksa çizilmez", () => {
    const { container } = render(<ArrivalClock items={[]} engines={["google"]} />);
    expect(container.querySelector(".trf-clock")).toBeNull();
  });
});
