// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Faz 66 HUD: Değişiklikler akış şeridi — gerçek kayıtlardan sayar, yüklenmemiş aralığı sıfır göstermez, tıklama güne gider. */
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { PageChange } from "@/api/types";
import { buildStream, ChangeStream } from "./ChangesHud";

afterEach(cleanup);

const NOW = new Date("2026-11-09T09:00:00Z"); // Türkiye 12:00
const row = (id: number, iso: string, kind: string) =>
  ({ id, project_id: 1, page_id: 1, run_id: 1, detected_at: iso, kind, fields: [], important: 1, from_snapshot_id: null, to_snapshot_id: null,
    summary_tr: "", url: "https://x.test/", path: "/", page_type: null, project_name: "X" }) as unknown as PageChange;

describe("değişim akışı", () => {
  it("gün ve saat kutularını tür başına sayar", () => {
    const rows = [row(3, "2026-11-09T08:30:00Z", "new"), row(2, "2026-11-09T07:10:00Z", "removed"), row(1, "2026-11-07T10:00:00Z", "changed")];
    const s = buildStream(rows, false, NOW);
    expect(s.days.at(-1)).toMatchObject({ key: "2026-11-09", total: 2, state: "loaded" });
    expect(s.days.at(-1)?.counts).toEqual({ new: 1, removed: 1 });
    expect(s.days.find((d) => d.key === "2026-11-07")?.total).toBe(1);
    expect(s.hours[0]?.n).toBe(1);
    expect(s.hours[1]?.n).toBe(1);
    expect(s.kindTotals).toEqual({ new: 1, removed: 1, changed: 1 });
    expect(s.days.every((d) => d.state === "loaded")).toBe(true);
  });

  it("daha eski kayıt yüklenmemişse eski günler 'yüklenmedi' kalır, sıfır sayılmaz", () => {
    const s = buildStream([row(2, "2026-11-09T08:00:00Z", "new"), row(1, "2026-11-08T08:00:00Z", "new")], true, NOW);
    expect(s.days.map((d) => d.state)).toEqual(["missing", "missing", "missing", "missing", "missing", "partial", "loaded"]);
    expect(s.hours[0]?.missing).toBe(false);
    expect(s.hours[23]?.missing).toBe(false); // 24 saat önce: 8 Kasım 09:00 > en eski kayıt
  });

  it("kayıtlı güne tıklamak o güne gider; kayıt yoksa sakin", () => {
    const onJump = vi.fn();
    const today = new Date().toISOString();
    render(<ChangeStream rows={[row(1, today, "changed")]} hasMore={false} onJump={onJump} />);
    fireEvent.click(screen.getByRole("button", { name: /1 değişiklik — kayıtlara git/ }));
    expect(onJump).toHaveBeenCalledTimes(1);
    expect(screen.getByText("Değişti · 1")).toBeTruthy();
    cleanup();
    render(<ChangeStream rows={[]} hasMore={false} onJump={onJump} />);
    expect(screen.getByText("Bu aralıkta kayıt yok")).toBeTruthy();
    expect(screen.queryAllByRole("button").length).toBe(0);
  });
});
