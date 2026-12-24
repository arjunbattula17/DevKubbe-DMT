// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Karşılama: yalnız projesiz yeni kurulumda ve bir kez; amaç seçimi atlanabilir ve kaydedilir. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import { AuthGate } from "@/features/auth/AuthGate";
import { tr } from "@/i18n/tr";
import { setFirstSteps, setMenuLayout, setPurposes, workspaceNow } from "@/lib/workspace";
import { purposeLayout } from "@/navLayout";
import { WelcomeDialog } from "./WelcomeDialog";

const w = tr.welcome;

function renderDialog(projects: unknown[]) {
  const fetched = vi.fn(async (input: string) => {
    const { pathname } = new URL(String(input), "http://pcc.test");
    if (pathname === "/api/auth/status") return Response.json({ mode: "desktop", version: "0.8.7", login_required: false, setup_done: true });
    if (pathname === "/api/projects") return Response.json(projects);
    return Response.json({ detail: "yok" }, { status: 404 });
  });
  vi.stubGlobal("fetch", fetched);
  const Where = () => {
    const at = useLocation();
    return <output>{at.pathname + at.search}</output>;
  };
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <CoreProvider><AuthGate><MemoryRouter><WelcomeDialog /><Where /></MemoryRouter></AuthGate></CoreProvider>
    </QueryClientProvider>,
  );
  return fetched;
}

const proto = HTMLDialogElement.prototype;
const orig = { showModal: proto.showModal, close: proto.close };

beforeEach(() => {
  // jsdom'da <dialog> yöntemleri yok.
  proto.showModal = function showModal(this: HTMLDialogElement) { this.open = true; };
  proto.close = function close(this: HTMLDialogElement) { this.open = false; };
  setPurposes([]);
  setMenuLayout(null);
  setFirstSteps("");
  window.localStorage.clear();
});
afterEach(() => {
  cleanup();
  Object.assign(proto, orig);
  vi.unstubAllGlobals();
  setEndpoint(null);
});

describe("karşılama penceresi", () => {
  it("iki kurulum yolu yan yana ve eşit görünür; yapay zekâ yolu kendi adresini açar", async () => {
    renderDialog([]);
    const ai = await screen.findByRole("button", { name: tr.setup.assistant.entry });
    expect(ai.className).toBe(screen.getByRole("button", { name: w.start }).className);
    fireEvent.click(ai);
    expect(screen.getByRole("status").textContent).toBe("/kurulum?yontem=asistan");
    expect(window.localStorage.getItem("pcc.ilk-adimlar")).toBe("acik");
  });

  it("amaç çoklu seçilir ve kaydedilir; ana düğme Kurulum'a götürür, pencere yeniden çıkmaz", async () => {
    renderDialog([]);
    fireEvent.click(await screen.findByRole("checkbox", { name: w.purposes.blog }));
    fireEvent.click(screen.getByRole("checkbox", { name: w.purposes.mobil }));
    expect(JSON.parse(window.localStorage.getItem("pcc.amac") ?? "[]")).toEqual(["blog", "mobil"]);
    // Menü seçime göre sadeleşir; "Hepsi" menüyü değiştirmez.
    expect(workspaceNow().menu).toEqual(purposeLayout(["blog", "mobil"]));
    // "Hepsi" tek başına durur.
    fireEvent.click(screen.getByRole("checkbox", { name: w.purposes.hepsi }));
    expect(screen.getAllByRole<HTMLInputElement>("checkbox").filter((c) => c.checked)).toHaveLength(1);
    expect(workspaceNow().menu).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: w.start }));
    expect(screen.getByRole("status").textContent).toBe("/kurulum");
    expect(window.localStorage.getItem("pcc.ilk-adimlar")).toBe("acik");
    cleanup();
    const fetched = renderDialog([]);
    await waitFor(() => expect(fetched.mock.calls.some(([u]) => String(u).includes("/api/projects"))).toBe(true));
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("seçim yapmadan geçilebilir", async () => {
    renderDialog([]);
    fireEvent.click(await screen.findByRole("button", { name: w.later }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByRole("status").textContent).toBe("/");
    expect(window.localStorage.getItem("pcc.menu.duzen")).toBeNull();
  });

  it("projesi olan kullanıcıda açılmaz", async () => {
    const fetched = renderDialog([{ id: 1, name: "Örnek", primary_domain: "ornek.com", tags: [] }]);
    await waitFor(() => expect(fetched.mock.calls.some(([u]) => String(u).includes("/api/projects"))).toBe(true));
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
