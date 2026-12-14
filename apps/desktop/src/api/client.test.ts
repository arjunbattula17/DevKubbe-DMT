// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { describe, expect, it } from "vitest";
import { ApiError, retryQuery } from "./client";

describe("sorgu yeniden denemesi", () => {
  it("istemci hatası yeniden denenmez", () => {
    expect(retryQuery(0, new ApiError(404, "yok"))).toBe(false);
    expect(retryQuery(0, new ApiError(403, "yetki yok"))).toBe(false);
    expect(retryQuery(0, new ApiError(422, "geçersiz"))).toBe(false);
  });
  it("ağ hatası, sunucu hatası, 408 ve 429 bir kez denenir", () => {
    for (const status of [0, 500, 503, 408, 429]) {
      expect(retryQuery(0, new ApiError(status, "hata"))).toBe(true);
      expect(retryQuery(1, new ApiError(status, "hata"))).toBe(false);
    }
    expect(retryQuery(0, new TypeError("Failed to fetch"))).toBe(true);
  });
});
