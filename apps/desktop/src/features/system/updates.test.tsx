// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Faz 62: uygulama yeni sürümle ilk açıldığında "güncellendi" şeridi ve Windows bildirimi; ilk kurulumda ve aynı
 * sürümle açılışta çıkmaz. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import { webBridge } from "@/bridge/web";
import { tr } from "@/i18n/tr";
import { APP_VERSION } from "@/lib/version";
import type { UpdateInfo } from "@/api/types";
import { pickUpdate, UpdatedNotice } from "./updates";

const KEY = "pcc-son-surum";

function renderNotice() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <CoreProvider>
        <UpdatedNotice />
      </CoreProvider>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn(async () =>
    Response.json({ mode: "desktop", version: APP_VERSION, login_required: false, setup_done: true })));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  setEndpoint(null);
  localStorage.clear();
});

describe("Güncellendi bildirimi", () => {
  it("eski sürümden yeniye geçince şerit ve bildirim çıkar, Tamam kapatır", async () => {
    const notify = vi.spyOn(webBridge, "notify").mockResolvedValue();
    localStorage.setItem(KEY, "0.0.1");
    renderNotice();
    expect(await screen.findByText(tr.settings.updatedBanner(APP_VERSION))).toBeTruthy();
    await waitFor(() => expect(notify).toHaveBeenCalledWith(tr.settings.updatedToastTitle(APP_VERSION), `0.0.1 → ${APP_VERSION}`));
    expect(localStorage.getItem(KEY)).toBe(APP_VERSION);
    fireEvent.click(screen.getByText(tr.settings.updatedOk));
    expect(screen.queryByText(tr.settings.updatedBanner(APP_VERSION))).toBeNull();
  });

  it("ilk kurulumda ve aynı sürümle açılışta çıkmaz", async () => {
    const notify = vi.spyOn(webBridge, "notify").mockResolvedValue();
    renderNotice();
    await waitFor(() => expect(localStorage.getItem(KEY)).toBe(APP_VERSION));
    cleanup();
    renderNotice();
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByText(tr.settings.updatedBanner(APP_VERSION))).toBeNull();
    expect(notify).not.toHaveBeenCalled();
  });
});

describe("Güncelleme kaynağı seçimi (Faz 83)", () => {
  const info = (version: string | undefined, source?: "public", extra: Partial<UpdateInfo> = {}): UpdateInfo => ({
    current: "0.7.49", min_client_version: "0.6.0", available: !!version, version, source, ...extra,
  });

  it("yayında olan en yeni sürümü seçer; eşitse merkezi sunucuyu", () => {
    expect(pickUpdate(info("0.8.0"), info("0.8.1", "public"))?.source).toBe("public");
    expect(pickUpdate(info("0.8.1"), info("0.8.0", "public"))?.source).toBeUndefined();
    expect(pickUpdate(info("0.8.0"), info("0.8.0", "public"))?.source).toBeUndefined();
  });

  it("yalnız biri yayındaysa onu, hiçbiri yoksa nedeni olan kaydı verir", () => {
    expect(pickUpdate(undefined, info("0.8.0", "public"))?.version).toBe("0.8.0");
    expect(pickUpdate(info(undefined, undefined, { reason_tr: "yok" }), info("0.8.0", "public"))?.version).toBe("0.8.0");
    expect(pickUpdate(info(undefined, undefined, { reason_tr: "sunucuda paket yok" }), undefined)?.reason_tr).toBe("sunucuda paket yok");
    expect(pickUpdate(undefined, undefined)).toBeUndefined();
  });

  it("istenen en düşük istemci sürümü iki kaynağın büyüğüdür", () => {
    expect(pickUpdate(info("0.8.0", undefined, { min_client_version: "0.7.0" }), info("0.8.0", "public"))?.min_client_version).toBe("0.7.0");
  });
});

