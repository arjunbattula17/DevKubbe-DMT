// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Ortak işlem bildirimi: yığın sınırı, aynı kartın yığılmaması, süre dolunca kapanma, tekrar dene. */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Toaster } from "@/components/Toaster";
import { tr } from "@/i18n/tr";
import { MAX_TOASTS, resetToasts, TOAST_MS, toast } from "./toast";

beforeEach(() => {
  vi.useFakeTimers();
  resetToasts();
});
afterEach(() => {
  cleanup();
  resetToasts();
  vi.useRealTimers();
});

describe("toast", () => {
  it("başarı kartı süresi dolunca kapanır; aynı kart iki kez eklenmez", () => {
    render(<Toaster />);
    act(() => {
      toast.ok("Kaydedildi");
      toast.ok("Kaydedildi");
    });
    expect(screen.getAllByText("Kaydedildi")).toHaveLength(1);
    act(() => vi.advanceTimersByTime(TOAST_MS.ok + 10));
    expect(screen.queryByText("Kaydedildi")).toBeNull();
  });

  it("en çok MAX_TOASTS kart; fazlası en eskiyi düşürür", () => {
    render(<Toaster />);
    act(() => {
      for (let i = 0; i <= MAX_TOASTS; i++) toast.info(`Not ${i}`);
    });
    expect(screen.queryByText("Not 0")).toBeNull();
    expect(screen.getByText(`Not ${MAX_TOASTS}`)).toBeTruthy();
  });

  it("hata kartı 'tekrar dene' eylemini çalıştırır ve kapanır", () => {
    const run = vi.fn();
    render(<Toaster />);
    act(() => {
      toast.error(tr.toast.failed, "Sunucu yanıt vermedi", { label: tr.toast.retry, run });
    });
    expect(screen.getByRole("alert").textContent).toContain("Sunucu yanıt vermedi");
    fireEvent.click(screen.getByRole("button", { name: tr.toast.retry }));
    expect(run).toHaveBeenCalledTimes(1);
    expect(screen.queryByText("Sunucu yanıt vermedi")).toBeNull();
  });
});
