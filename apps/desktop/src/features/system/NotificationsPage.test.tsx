// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Bildirimler (Faz 66 HUD): gün grupları, önem/kaynak süzgeci, okunmamış işareti; kart kaynağa göre simge alır. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import type { NotificationItem } from "@/api/types";
import { noteLevel, noteSource } from "@/components/NoteFeed";
import { AuthGate } from "@/features/auth/AuthGate";
import { NotificationsPage } from "./NotificationsPage";

const ago = (min: number) => new Date(Date.now() - min * 60_000).toISOString();
const note = (id: number, kind: string, severity: NotificationItem["severity"], title: string, min: number, read = false): NotificationItem => ({
  id, ts: ago(min), project_id: null, kind, severity, title_tr: title, body_tr: null, read_at: read ? ago(min) : null,
});
const ITEMS = [
  note(1, "coolify.deploy_failed", "error", "Deploy başarısız", 1),
  note(2, "repo.push", "info", "Yeni commit", 2),
  note(3, "coolify.deploy_ok", "success", "Deploy tamam", 3, true),
  note(4, "updates.published", "info", "Sürüm yayınlandı", 60 * 24 * 5, true),
];

function renderPage() {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string) => {
      const { pathname } = new URL(String(input), "http://pcc.test");
      if (pathname === "/api/auth/status") return Response.json({ mode: "desktop", version: "0.7.9", login_required: false, setup_done: true });
      if (pathname === "/api/notifications") return Response.json({ items: ITEMS, unread: 2 });
      return new Response(JSON.stringify({ detail: "yok" }), { status: 404, headers: { "Content-Type": "application/json" } });
    }),
  );
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <CoreProvider>
        <AuthGate>
          <MemoryRouter>
            <NotificationsPage />
          </MemoryRouter>
        </AuthGate>
      </CoreProvider>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  setEndpoint(null);
});

describe("Bildirimler sayfası", () => {
  it("türü kaynağa, önemi seviyeye çevirir (bilinmeyen tür 'diğer')", () => {
    expect(noteSource("coolify.deploy_ok")).toBe("coolify");
    expect(noteSource("site.alert.resolved")).toBe("site");
    expect(noteSource("yeni.tur")).toBe("other");
    expect(noteLevel(ITEMS[0]!)).toBe("bad");
    expect(noteLevel(ITEMS[2]!)).toBe("ok");
  });

  it("günlere ayırır, okunmamışı işaretler, önem ve kaynak süzgeci çalışır", async () => {
    renderPage();
    const today = await screen.findByRole("region", { name: "BUGÜN" });
    expect(within(today).getAllByRole("listitem")).toHaveLength(3);
    expect(within(today).getAllByRole("img", { name: "Okunmamış" })).toHaveLength(2);
    expect(screen.getByText("Sürüm yayınlandı")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /HATA/ }));
    expect(screen.getByText("Deploy başarısız")).toBeTruthy();
    expect(screen.queryByText("Yeni commit")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /HATA/ }));

    fireEvent.click(screen.getByRole("button", { name: /Sunucu ve deploy/ }));
    expect(screen.getByText("Deploy tamam")).toBeTruthy();
    expect(screen.queryByText("Sürüm yayınlandı")).toBeNull();
  });
});
