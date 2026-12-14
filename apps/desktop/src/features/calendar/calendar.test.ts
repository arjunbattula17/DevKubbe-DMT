// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { describe, expect, it } from "vitest";
import type { CalendarItem } from "@/api/types";
import { addDays, groupItems, itemsOnDay, monthGrid, shiftMonth } from "./calendar";

const item = (over: Partial<CalendarItem> = {}): CalendarItem => ({
  id: 1, project_id: 1, project_name: "Umre", source: "file", ext_id: "a", title: "Ölçüm", description: null,
  kind: "olcum", due_date: "2026-10-14", deadline: null, condition: null, deps: [], file_status: "bekliyor",
  file_added: null, file_closed: null, result: null, source_path: "C:/x/.claude/takvim.json", in_file: true,
  override_status: null, override_due: null, override_note: null, override_at: null, created_at: "2026-10-15T00:00:00Z",
  updated_at: "2026-10-15T00:00:00Z", status: "bekliyor", closed_by: null, due: "2026-10-14", late: false, group: "today",
  mode: "yok", mode_source: "guess", prompt_hint: null, claude_ready: false, claude_run: null,
  claude_verdict: null, claude_note: null, claude_next: null, claude_at: null, claude_waiting: false,
  ...over,
});

describe("Kontrol Takvimi", () => {
  it("ay ızgarası pazartesiden başlar", () => {
    const weeks = monthGrid("2026-10");
    expect(weeks[0]?.slice(0, 4)).toEqual([null, null, null, "2026-10-01"]); // 1 Ekim 2026 perşembe
    expect(weeks.flat().filter(Boolean)).toHaveLength(31);
    expect(weeks.every((w) => w.length === 7)).toBe(true);
  });

  it("ay kaydırma yıl sınırını geçer", () => {
    expect(shiftMonth("2026-12", 1)).toBe("2027-01");
    expect(shiftMonth("2026-01", -1)).toBe("2025-12");
    expect(addDays("2026-10-31", 1)).toBe("2026-11-01");
  });

  it("pencereli madde aralıktaki her günde görünür", () => {
    const w = item({ due: "2026-10-20", deadline: "2026-10-24" });
    expect(itemsOnDay([w], "2026-10-22")).toHaveLength(1);
    expect(itemsOnDay([w], "2026-10-25")).toHaveLength(0);
    expect(itemsOnDay([item({ due: null, group: "conditional" })], "2026-10-14")).toHaveLength(0);
  });

  it("gruplar çekirdekten gelir", () => {
    const g = groupItems([item(), item({ id: 2, group: "overdue" }), item({ id: 3, group: "closed" })]);
    expect(g.today).toHaveLength(1);
    expect(g.overdue[0]?.id).toBe(2);
    expect(g.closed).toHaveLength(1);
    expect(g.later).toEqual([]);
  });
});
