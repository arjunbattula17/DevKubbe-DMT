// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Çalışma alanı: sabitlenenler, son kullanılanlar, dar menü, kaldığın sayfadan devam. */
import { afterEach, describe, expect, it } from "vitest";
import { act, renderHook } from "@testing-library/react";
import {
  clearRecent,
  initialRoute,
  isAppPath,
  MAX_PINS,
  pushRecent,
  recordVisit,
  restoreTarget,
  setNarrow,
  setPinned,
  setRestore,
  togglePin,
  useWorkspace,
} from "./workspace";

afterEach(() => {
  localStorage.clear();
  clearRecent();
  setNarrow(false);
  setRestore(true);
});

describe("saf yardımcılar", () => {
  it("yalnız uygulama içi yol kabul edilir", () => {
    expect(isAppPath("/trafik?sekme=sorgular")).toBe(true);
    expect(isAppPath("//kotu.example.com/x")).toBe(false);
    expect(isAppPath("https://kotu.example.com")).toBe(false);
    expect(isAppPath("/widget")).toBe(false);
  });

  it("son kullanılanlar: en yeni başta, tekrar yok, sınırlı", () => {
    expect(pushRecent(["/a", "/b"], "/b")).toEqual(["/b", "/a"]);
    expect(pushRecent(["/a", "/b", "/c"], "/d", 3)).toEqual(["/d", "/a", "/b"]);
  });

  it("sabitleme aç/kapa; sınır dolunca eklenmez", () => {
    expect(togglePin(["/a"], "/b")).toEqual(["/a", "/b"]);
    expect(togglePin(["/a", "/b"], "/a")).toEqual(["/b"]);
    const full = Array.from({ length: MAX_PINS }, (_, i) => `/p${i}`);
    expect(togglePin(full, "/yeni")).toEqual(full);
  });

  it("açılış yolu: yalnız ana sayfadan açılırken ve tercih açıkken", () => {
    expect(initialRoute("", true, "/takvim")).toBe("/takvim");
    expect(initialRoute("#/", true, "/takvim")).toBe("/takvim");
    expect(initialRoute("#/bulgular", true, "/takvim")).toBeNull();
    expect(initialRoute("#/widget", true, "/takvim")).toBeNull();
    expect(initialRoute("", false, "/takvim")).toBeNull();
    expect(initialRoute("", true, null)).toBeNull();
    expect(initialRoute("", true, "/")).toBeNull();
    expect(initialRoute("", true, "//kotu.example.com")).toBeNull();
  });
});

describe("depo", () => {
  it("ziyaret son kullanılanlara ve son sayfaya yazılır; geri yükleme kapatılabilir", () => {
    recordVisit("/takvim");
    recordVisit("/bulgular?sekme=gorevler");
    recordVisit("/takvim");
    const { result } = renderHook(() => useWorkspace());
    expect(result.current.recent).toEqual(["/takvim", "/bulgular?sekme=gorevler"]);
    expect(restoreTarget("")).toBe("/takvim");
    act(() => setRestore(false));
    expect(restoreTarget("")).toBeNull();
  });

  it("sabitlenenler ve dar menü kancada güncellenir ve saklanır", () => {
    const { result } = renderHook(() => useWorkspace());
    expect(result.current.pins).toEqual([]);
    act(() => result.current.togglePinned("/trafik"));
    expect(result.current.isPinned("/trafik")).toBe(true);
    expect(JSON.parse(localStorage.getItem("pcc.sabitlenenler") ?? "[]")).toEqual(["/trafik"]);
    act(() => setPinned("/trafik", false));
    expect(result.current.pins).toEqual([]);
    act(() => result.current.setNarrow(true));
    expect(result.current.narrow).toBe(true);
    expect(localStorage.getItem("pcc.menu.dar")).toBe("1");
  });

  it("bozuk kayıt varsayılana döner", () => {
    localStorage.setItem("pcc.sabitlenenler", "{bozuk");
    localStorage.setItem("pcc.son-kullanilanlar", JSON.stringify(["/ok", 5, "https://x.example"]));
    // Önbellek bir yazmayla tazelenir.
    setNarrow(false);
    const { result } = renderHook(() => useWorkspace());
    expect(result.current.pins).toEqual([]);
    expect(result.current.recent).toEqual(["/ok"]);
  });
});
