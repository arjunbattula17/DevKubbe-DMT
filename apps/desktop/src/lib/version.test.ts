// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { describe, expect, it } from "vitest";
import { APP_VERSION, isOlder, versionParts } from "./version";

describe("sürüm karşılaştırma", () => {
  it("çekirdekteki kuralla aynı", () => {
    expect(versionParts("v0.6.1-beta.2")).toEqual([0, 6, 1]);
    expect(versionParts(null)).toEqual([0]);
    expect(isOlder("0.4.9", "0.5.0")).toBe(true);
    expect(isOlder("0.5", "0.5.0")).toBe(true);
    expect(isOlder("0.5.0", "0.5.0")).toBe(false);
    expect(isOlder("0.10.0", "0.9.9")).toBe(false);
    expect(APP_VERSION).toMatch(/^\d+\.\d+\.\d+/);
  });
});
