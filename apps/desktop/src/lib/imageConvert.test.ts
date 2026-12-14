// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { describe, expect, it } from "vitest";
import { fitSize, targetMime } from "./imageConvert";

describe("imageConvert", () => {
  it("uzun kenarı sınıra çeker, büyütmez", () => {
    expect(fitSize(3200, 1800, 1600)).toEqual({ width: 1600, height: 900 });
    expect(fitSize(900, 2400, 1600)).toEqual({ width: 600, height: 1600 });
    expect(fitSize(800, 600, 1600)).toEqual({ width: 800, height: 600 });
  });

  it("kapak uzantısından hedef biçim", () => {
    expect(targetMime(".webp")).toBe("image/webp");
    expect(targetMime(".JPG")).toBe("image/jpeg");
    expect(targetMime(".png")).toBe("image/png");
    expect(targetMime(null)).toBe("image/webp");
    expect(targetMime(".avif")).toBeNull();
  });
});
