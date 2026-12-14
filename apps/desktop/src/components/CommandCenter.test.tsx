// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Komut merkezi (Ctrl+K) ve uygulama kısayolları (Faz 85). */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import { AuthGate } from "@/features/auth/AuthGate";
import { AuthContext, type AuthInfo } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { GO_TARGETS, SHORTCUT_GROUPS } from "@/lib/shortcuts";
import { clearRecent, setNarrow, setPinned, setSingleKey, useWorkspace } from "@/lib/workspace";
import { openCommandCenter } from "@/lib/commandBus";
import { useGlobalShortcuts } from "@/lib/shortcuts";
import { CommandCenter } from "./CommandCenter";
import { ShortcutsDialog } from "./Shortcuts";

const PROJECTS = [
  { id: 7, slug: "umre", name: "Örnek Umre", status: "active", primary_domain: "ornekumre.com", tags: [] },
  { id: 9, slug: "ornekgezi", name: "Örnek Gezi", status: "active", primary_domain: "ornekgezi.example", tags: ["turizm"] },
];

function mockApi() {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string) => {
      const { pathname } = new URL(String(input), "http://pcc.test");
      if (pathname === "/api/auth/status") return Response.json({ mode: "desktop", version: "0.5.0", login_required: false, setup_done: true });
      if (pathname === "/api/projects") return Response.json(PROJECTS);
      if (pathname === "/api/settings") return Response.json({ "appearance.theme": "dark" });
      if (pathname === "/api/notifications") return Response.json({ unread: 0, items: [] });
      if (pathname === "/api/search") return Response.json([]);
      return new Response(JSON.stringify({ detail: "yok" }), { status: 404, headers: { "Content-Type": "application/json" } });
    }),
  );
}

function Where() {
  const { pathname, search } = useLocation();
  return <output data-testid="where">{`${pathname}${search}`}</output>;
}

function Narrow() {
  const { narrow } = useWorkspace();
  return <output data-testid="narrow">{String(narrow)}</output>;
}

function Shell() {
  useGlobalShortcuts();
  return (
    <>
      <input aria-label="yazi" />
      <Where />
      <Narrow />
      <CommandCenter />
      <ShortcutsDialog />
    </>
  );
}

/** Sunucu kipindeki bir kullanıcı (AuthGate masaüstü kipinde açılır, bağlam üstüne yazılır). */

async function renderShell(path = "/", auth?: AuthInfo) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const shell = (
    <MemoryRouter initialEntries={[path]}>
      <Shell />
    </MemoryRouter>
  );
  render(
    <QueryClientProvider client={qc}>
      <CoreProvider>
        <AuthGate>
          {auth ? <AuthContext.Provider value={auth}>{shell}</AuthContext.Provider> : shell}
        </AuthGate>
      </CoreProvider>
    </QueryClientProvider>,
  );
  // AuthGate kimlik durumunu eşzamansız okur; kabuk çizilene kadar beklenir.
  await screen.findByTestId("where");
}

const where = () => screen.getByTestId("where").textContent;
const key = (k: string, init: KeyboardEventInit = {}, target: Element | Window = window) =>
  act(() => {
    target.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true, ...init }));
  });

beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function showModal(this: HTMLDialogElement) {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function close(this: HTMLDialogElement) {
    this.open = false;
  };
  Element.prototype.scrollIntoView = function scrollIntoView() {};
});

beforeEach(() => {
  localStorage.clear();
  clearRecent();
  setNarrow(false);
  setSingleKey(true);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  setEndpoint(null);
});

describe("komut merkezi", () => {
  it("Ctrl+K açar; boşken komutlar ve sayfalar listelenir", async () => {
    mockApi();
    await renderShell();
    key("k", { ctrlKey: true });
    const box = await screen.findByRole("combobox", { name: tr.command.placeholder });
    expect(box).toBe(document.activeElement);
    const list = screen.getByRole("listbox");
    expect(within(list).getByRole("option", { name: /Kontrol Takvimi/ })).toBeTruthy();
    expect(within(list).getByRole("option", { name: new RegExp(tr.command.cmd.shortcuts) })).toBeTruthy();
  });

  it("Türkçe harfsiz arama sayfayı bulur, Enter gider ve pencere kapanır", async () => {
    mockApi();
    await renderShell();
    act(() => openCommandCenter());
    const box = await screen.findByRole("combobox");
    fireEvent.change(box, { target: { value: "gundem" } });
    const first = await screen.findByRole("option", { name: /Gündem Radarı/ });
    expect(first.getAttribute("aria-selected")).toBe("true");
    fireEvent.keyDown(box, { key: "Enter" });
    expect(where()).toBe("/gundem");
    expect(screen.queryByRole("combobox")).toBeNull();
  });

  it("projeler alan adıyla da bulunur; ok tuşlarıyla seçilir", async () => {
    mockApi();
    await renderShell();
    act(() => openCommandCenter());
    const box = await screen.findByRole("combobox");
    fireEvent.change(box, { target: { value: "ornekgezi" } });
    const option = await screen.findByRole("option", { name: /Örnek Gezi/ });
    // Sayfalarda eşleşme yoksa ilk satır projedir.
    expect(option.getAttribute("aria-selected")).toBe("true");
    fireEvent.click(option);
    expect(where()).toBe("/projeler/9");
  });

  it("sonuç yoksa açıklayıcı boş durum", async () => {
    mockApi();
    await renderShell();
    act(() => openCommandCenter());
    const box = await screen.findByRole("combobox");
    fireEvent.change(box, { target: { value: "qqqzzz" } });
    // Görünür boş durum + ekran okuyucuya duyurulan durum satırı.
    const dialog = document.querySelector(".cmd-dialog") as HTMLElement;
    await vi.waitFor(() => expect(within(dialog).getByRole("status").textContent).toBe(tr.command.empty("qqqzzz")));
    expect(document.querySelector(".cmd-empty-title")?.textContent).toBe(tr.command.empty("qqqzzz"));
    expect(screen.getByRole("listbox", { hidden: true }).hidden).toBe(true);
  });

  it("sabitlenen sayfa üstte gelir; komutla sabitleme kaldırılır", async () => {
    mockApi();
    setPinned("/trafik", true);
    await renderShell("/trafik");
    act(() => openCommandCenter());
    const group = await screen.findByRole("group", { name: tr.command.sections.pinned });
    expect(within(group).getByRole("option", { name: /Trafik/ })).toBeTruthy();
    const box = screen.getByRole("combobox");
    fireEvent.change(box, { target: { value: "sabitlemesini kaldir" } });
    fireEvent.click(await screen.findByRole("option", { name: new RegExp(tr.command.cmd.unpin) }));
    expect(JSON.parse(localStorage.getItem("pcc.sabitlenenler") ?? "[]")).toEqual([]);
  });
});

describe("komut merkezi: tema", () => {
  it("tema komutu yok (arayüz her zaman koyu HUD)", async () => {
    mockApi();
    await renderShell();
    act(() => openCommandCenter());
    fireEvent.change(await screen.findByRole("combobox"), { target: { value: "görünüm" } });
    await screen.findByRole("option", { name: /Genel/ });
    expect(screen.queryByRole("option", { name: /Tema:/ })).toBeNull();
  });
});

describe("kısayollar", () => {
  it("Ctrl+B dar menüyü aç/kapa yapar; Ctrl+, Ayarlar'a gider", async () => {
    mockApi();
    await renderShell();
    key("b", { ctrlKey: true });
    expect(screen.getByTestId("narrow").textContent).toBe("true");
    key("b", { ctrlKey: true });
    expect(screen.getByTestId("narrow").textContent).toBe("false");
    key(",", { ctrlKey: true });
    expect(where()).toBe("/ayarlar");
  });

  it("G ardından harf sayfaya gider; yazı alanında çalışmaz", async () => {
    mockApi();
    await renderShell();
    key("g");
    key("t");
    expect(where()).toBe("/takvim");
    const input = screen.getByRole("textbox", { name: "yazi" });
    input.focus();
    key("g", {}, input);
    key("b", {}, input);
    expect(where()).toBe("/takvim");
  });

  it("tek harfli kısayollar kapatılınca G ve ? çalışmaz; Ctrl'li olanlar çalışır", async () => {
    mockApi();
    setSingleKey(false);
    await renderShell();
    key("g");
    key("t");
    key("?");
    expect(where()).toBe("/");
    expect(screen.queryByRole("heading", { name: tr.shortcuts.title })).toBeNull();
    key("b", { ctrlKey: true });
    expect(screen.getByTestId("narrow").textContent).toBe("true");
  });

  it("kısayol tablosundaki her 'G sonra harf' satırının bir hedefi var", () => {
    const go = SHORTCUT_GROUPS[1]!.rows.map((r) => r.keys[2]!.toLocaleLowerCase("tr-TR"));
    for (const k of go) expect(GO_TARGETS[k], k).toBeTruthy();
    expect(Object.keys(tr.shortcuts.go).every((k) => GO_TARGETS[k])).toBe(true);
  });

  it("? kısayol listesini açar", async () => {
    mockApi();
    await renderShell();
    key("?");
    expect(await screen.findByRole("heading", { name: tr.shortcuts.title })).toBeTruthy();
    expect(screen.getByText(tr.shortcuts.items.command)).toBeTruthy();
  });

  it("terminalde Ctrl+K kabuğa bırakılır", async () => {
    mockApi();
    await renderShell();
    const term = document.createElement("div");
    term.className = "xterm";
    const area = document.createElement("textarea");
    term.appendChild(area);
    document.body.appendChild(term);
    key("k", { ctrlKey: true }, area);
    expect(screen.queryByRole("combobox")).toBeNull();
    term.remove();
  });
});
