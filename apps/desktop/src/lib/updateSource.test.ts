// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { describe, expect, it } from "vitest";
import { normalizeUpdateUrl } from "./updateSource";

describe("güncelleme kaynağı adresi", () => {
  it("yalnız kök https adresini kabul eder", () => {
    expect(normalizeUpdateUrl("https://Indir.Ornek.com/")).toBe("https://indir.ornek.com");
    expect(normalizeUpdateUrl(" https://indir.ornek.com:8443 ")).toBe("https://indir.ornek.com:8443");
    expect(normalizeUpdateUrl("http://127.0.0.1:18081")).toBe("http://127.0.0.1:18081");
  });

  it("boş, yol içeren, düz http ya da bozuk adresi reddeder (kaynak kapalı)", () => {
    for (const bad of ["", "   ", "http://indir.ornek.com", "https://indir.ornek.com/yol", "https://kullanici@x.com",
      "ftp://x.com", "indir.ornek.com", "javascript:alert(1)", null, undefined, 5]) {
      expect(normalizeUpdateUrl(bad)).toBe("");
    }
  });
});

describe("GitHub sürüm kaynağı", () => {
  it("yalnız sahip/depo biçimini kabul eder (kabuk update.rs ile aynı kural)", async () => {
    const { normalizeGithubRepo } = await import("./updateSource");
    expect(normalizeGithubRepo(" sahip/devkubbe ")).toBe("sahip/devkubbe");
    expect(normalizeGithubRepo("org-1/repo.name_2")).toBe("org-1/repo.name_2");
    for (const bad of ["", "sahip", "sahip/", "/repo", "a/b/c", "sahip/.git", "a b/c", "https://github.com/a/b", null, 3]) {
      expect(normalizeGithubRepo(bad)).toBe("");
    }
  });
});
