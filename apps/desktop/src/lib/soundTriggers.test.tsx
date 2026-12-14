// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Faz 64: ses tetikleyicileri — ilk yüklemede çalmaz, yeni öğe gelince bir kez çalar, aynı öğe iki kez çalmaz. */
import { renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { NotificationItem, NotificationsResponse } from "@/api/types";
import { useAppNotificationSound } from "@/features/apps/useAppNotificationSound";
import { useInboxRinger } from "@/features/inbox/useInboxRinger";
import { useWidgetDaySound } from "@/features/system/useWidgetDaySound";
import { playEventSound, setQuietHours } from "./sounds";

const state: { notes: NotificationsResponse | undefined; settings: Record<string, unknown> | undefined } = { notes: undefined, settings: undefined };
const refetch = vi.fn();

vi.mock("@/api/hooks", () => ({
  useNotifications: () => ({ data: state.notes, refetch }),
  useSettings: () => ({ data: state.settings }),
}));

vi.mock("./sounds", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./sounds")>()),
  playEventSound: vi.fn(() => true),
  setQuietHours: vi.fn(),
}));

const play = vi.mocked(playEventSound);

const note = (id: number, kind: string, severity: NotificationItem["severity"] = "info"): NotificationItem => ({
  id, ts: "2026-11-06T09:00:00Z", project_id: 4, kind, severity, title_tr: `${kind} ${id}`, body_tr: null, read_at: null,
});
const list = (...items: NotificationItem[]): NotificationsResponse => ({ items, unread: items.length });

beforeEach(() => {
  state.notes = undefined;
  state.settings = undefined;
  play.mockClear();
  refetch.mockClear();
  vi.mocked(setQuietHours).mockClear();
});

afterEach(() => vi.useRealTimers());

describe("useInboxRinger", () => {
  it("ilk yüklemedeki mesaj bildirimi çalmaz; yeni inbox.new bir kez zil çalar", () => {
    const { rerender } = renderHook(() => useInboxRinger());
    expect(play).not.toHaveBeenCalled(); // veri yok
    state.notes = list(note(10, "inbox.new"), note(9, "appstore.review"));
    rerender();
    expect(play).not.toHaveBeenCalled(); // ilk yükleme: eski kayıtlar

    state.notes = list(note(11, "inbox.new"), note(10, "inbox.new"), note(9, "appstore.review"));
    rerender();
    expect(play).toHaveBeenCalledTimes(1);
    expect(play).toHaveBeenCalledWith("inbox", "ring");

    // Aynı liste yeniden gelir (yeni nesne): yine çalmaz.
    state.notes = list(note(11, "inbox.new"), note(10, "inbox.new"), note(9, "appstore.review"));
    rerender();
    expect(play).toHaveBeenCalledTimes(1);

    // Başka türde yeni bildirim zil çalmaz.
    state.notes = list(note(12, "crawl.nightly"), note(11, "inbox.new"));
    rerender();
    expect(play).toHaveBeenCalledTimes(1);
  });

  it("boş listeyle açılırsa ilk gelen mesaj çalar; sessiz saat ayarı motora iletilir; 60 sn'de bir yoklar", () => {
    vi.useFakeTimers();
    state.settings = { "notifications.quiet_enabled": true, "notifications.quiet_start": "23:00", "notifications.quiet_end": "08:00" };
    state.notes = list();
    const { rerender } = renderHook(() => useInboxRinger());
    expect(setQuietHours).toHaveBeenCalledWith({ enabled: true, start: "23:00", end: "08:00" });
    state.notes = list(note(1, "inbox.new"));
    rerender();
    expect(play).toHaveBeenCalledWith("inbox", "ring");
    vi.advanceTimersByTime(60_000);
    expect(refetch).toHaveBeenCalledWith({ cancelRefetch: false });
  });
});

describe("useAppNotificationSound", () => {
  it("yalnız yeni appstore.* bildirimi; bilgide notify, uyarıda alert; aynı anda gelenler tek ses", () => {
    state.notes = list(note(5, "appstore.status"));
    const { rerender } = renderHook(() => useAppNotificationSound());
    expect(play).not.toHaveBeenCalled();

    state.notes = list(note(7, "appstore.review"), note(6, "appstore.status", "success"), note(5, "appstore.status"));
    rerender();
    expect(play).toHaveBeenCalledTimes(1);
    expect(play).toHaveBeenLastCalledWith("apps", "notify");

    state.notes = list(note(8, "inbox.new"), note(7, "appstore.review"));
    rerender();
    expect(play).toHaveBeenCalledTimes(1);

    state.notes = list(note(10, "appstore.policy", "warning"), note(9, "appstore.review"), note(8, "inbox.new"));
    rerender();
    expect(play).toHaveBeenCalledTimes(2);
    expect(play).toHaveBeenLastCalledWith("apps", "alert");
  });
});

describe("useWidgetDaySound", () => {
  type P = { engine: string; end: string | undefined; placeholder: boolean };
  const setup = (initial: P) => renderHook((p: P) => useWidgetDaySound(p.engine, p.end, p.placeholder), { initialProps: initial });

  it("ilk görülen gün çalmaz; aynı motorda gün ilerleyince bir kez başarı sesi", () => {
    const { rerender } = setup({ engine: "all", end: undefined, placeholder: false });
    rerender({ engine: "all", end: "2026-11-04", placeholder: false });
    expect(play).not.toHaveBeenCalled();
    rerender({ engine: "all", end: "2026-11-04", placeholder: false });
    expect(play).not.toHaveBeenCalled();
    rerender({ engine: "all", end: "2026-11-05", placeholder: false });
    expect(play).toHaveBeenCalledTimes(1);
    expect(play).toHaveBeenCalledWith("widgetDay", "success");
    rerender({ engine: "all", end: "2026-11-05", placeholder: false });
    expect(play).toHaveBeenCalledTimes(1);
  });

  it("motor değişimi, yer tutucu veri ve geri giden gün çalmaz", () => {
    const { rerender } = setup({ engine: "all", end: "2026-11-05", placeholder: false });
    // Motor değişti, önceki motorun verisi yer tutucu olarak görünüyor.
    rerender({ engine: "bing", end: "2026-11-05", placeholder: true });
    rerender({ engine: "bing", end: "2026-11-03", placeholder: false });
    rerender({ engine: "all", end: "2026-11-05", placeholder: false });
    rerender({ engine: "all", end: "2026-11-04", placeholder: false });
    expect(play).not.toHaveBeenCalled();
    rerender({ engine: "bing", end: "2026-11-04", placeholder: false });
    expect(play).toHaveBeenCalledTimes(1);
  });
});
