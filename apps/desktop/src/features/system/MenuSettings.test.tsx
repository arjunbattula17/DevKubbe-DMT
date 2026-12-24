// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Ayarlar › Menü düzeni: göster/gizle, klavyeyle sırala, varsayılana dön; elle düzen amaç değişince ezilmez, sorulur. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import { AuthGate } from "@/features/auth/AuthGate";
import { tr } from "@/i18n/tr";
import { setMenuLayout, setPurposes, workspaceNow } from "@/lib/workspace";
import { purposeLayout } from "@/navLayout";
import { MenuSettings } from "./MenuSettings";

const t = tr.menuEdit;
const group = (name: string) => within(screen.getByRole("region", { name })).getAllByRole("listitem").map((li) => li.querySelector("span")?.textContent);
const button = (name: string) => screen.getByRole("button", { name });
const purpose = (name: string) => screen.getByRole("checkbox", { name });

async function open() {
  vi.stubGlobal("fetch", vi.fn(async (input: string) => {
    const { pathname } = new URL(String(input), "http://pcc.test");
    if (pathname === "/api/auth/status") return Response.json({ mode: "desktop", version: "0.8.7", login_required: false, setup_done: true });
    return Response.json({ detail: "yok" }, { status: 404 });
  }));
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <CoreProvider><AuthGate><MemoryRouter><MenuSettings /></MemoryRouter></AuthGate></CoreProvider>
    </QueryClientProvider>,
  );
  await screen.findByRole("heading", { name: tr.settings.menu.items.menu });
}

beforeEach(() => {
  setPurposes([]);
  setMenuLayout(null);
  window.localStorage.clear();
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  setEndpoint(null);
});

describe("menü düzeni ayarı", () => {
  it("sayfa gizlenir ve geri alınır; sabit ve yetkisiz sayfada anahtar yok, varsayılana dönünce kayıt kalmaz", async () => {
    await open();
    expect(screen.queryByRole("switch", { name: t.show(tr.nav.settings) })).toBeNull();
    expect(screen.queryByRole("switch", { name: t.show(tr.nav.team) })).toBeNull(); // yalnız sunucuda
    expect(button(t.reset).hasAttribute("disabled")).toBe(true);
    const radar = screen.getByRole("switch", { name: t.show(tr.nav.radar) });
    fireEvent.click(radar);
    expect(radar.getAttribute("aria-checked")).toBe("false");
    expect(workspaceNow().menu?.hidden).toEqual(["/gundem"]);
    expect(group(tr.nav.groups.blog)).toContain(tr.nav.radar); // listede yerinde durur
    fireEvent.click(button(t.reset));
    expect(window.localStorage.getItem("pcc.menu.duzen")).toBeNull();
    expect(radar.getAttribute("aria-checked")).toBe("true");
  });

  it("aşağı/yukarı düğmesi sırayı değiştirir, odak düğmede kalır, uçta bir şey olmaz", async () => {
    await open();
    const [first, second] = group(tr.nav.groups.blog) as [string, string];
    const down = button(t.down(first));
    down.focus();
    fireEvent.click(down);
    expect(group(tr.nav.groups.blog).slice(0, 2)).toEqual([second, first]);
    expect(document.activeElement).toBe(button(t.down(first)));
    expect(screen.getByText(t.moved(first, 2, 5))).toBeTruthy();
    const up = button(t.up(second));
    expect(up.getAttribute("aria-disabled")).toBe("true");
    fireEvent.click(up);
    expect(group(tr.nav.groups.blog).slice(0, 2)).toEqual([second, first]);
  });

  it("elle düzen yokken amaç menüyü sadeleştirir; elle düzen varken sorar ve düğmeyle uygular", async () => {
    await open();
    fireEvent.click(purpose(tr.welcome.purposes.blog));
    expect(workspaceNow().menu).toEqual(purposeLayout(["blog"]));
    expect(screen.queryByRole("button", { name: t.apply })).toBeNull();

    fireEvent.click(screen.getByRole("switch", { name: t.show(tr.nav.radar) }));
    const mine = workspaceNow().menu;
    fireEvent.click(purpose(tr.welcome.purposes.mobil));
    expect(workspaceNow().menu).toEqual(mine);
    expect(screen.getByRole("status").textContent).toBe(t.ask);
    fireEvent.click(button(t.apply));
    expect(workspaceNow().menu).toEqual(purposeLayout(["blog", "mobil"]));
    expect(screen.queryByText(t.ask)).toBeNull();
  });
});
