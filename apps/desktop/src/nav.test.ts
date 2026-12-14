// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Menü öğesi görünürlüğü: sol menü ve komut merkezi aynı kuralı (navVisible) kullanır. */
import { describe, expect, it } from "vitest";
import type { Me } from "@/api/types";
import type { AuthInfo } from "@/features/auth/context";
import { NAV, navVisible } from "./nav";

const local: AuthInfo = { server: false, me: null, status: null };
const server = (role: string): AuthInfo => ({ server: true, me: { id: 1, role } as unknown as Me, status: null });

describe("navVisible", () => {
  it("adminAny: yerelde herkese, sunucuda yalnız yöneticiye", () => {
    expect(navVisible("adminAny", local)).toBe(true);
    expect(navVisible("adminAny", server("admin"))).toBe(true);
    expect(navVisible("adminAny", server("editor"))).toBe(false);
    expect(navVisible("adminAny", server("viewer"))).toBe(false);
  });

  it("Mail Yönetimi menüden kaldırıldı", () => {
    expect(NAV.some((g) => g.key === "mail")).toBe(false);
  });

  it("diğer kapsamların kuralı değişmedi", () => {
    expect(navVisible(undefined, server("viewer"))).toBe(true);
    expect(navVisible("server", local)).toBe(false);
    expect(navVisible("server", server("viewer"))).toBe(true);
    expect(navVisible("admin", local)).toBe(false);
    expect(navVisible("admin", server("editor"))).toBe(false);
    expect(navVisible("admin", server("admin"))).toBe(true);
  });
});
