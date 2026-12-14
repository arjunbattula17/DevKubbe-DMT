// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Faz 64: ses ayarları kartı — anahtarlar ve ses düzeyi localStorage'a yazılır; "Dene" sesi zorla çalar. */
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DEFAULT_SOUND_PREFS, playSound, readSoundPrefs, SOUND_PREFS_KEY } from "@/lib/sounds";
import { SoundSettingsCard } from "./SoundSettings";

vi.mock("@/api/hooks", () => ({ useSettings: () => ({ data: { "notifications.quiet_enabled": false } }) }));
vi.mock("@/lib/sounds", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/sounds")>()),
  playSound: vi.fn(() => true),
  soundSupported: () => true,
}));

beforeEach(() => window.localStorage.clear());
afterEach(cleanup);

describe("SoundSettingsCard", () => {
  it("ana anahtar, olay anahtarı ve ses düzeyi saklanır; Dene olayın sesini çalar", () => {
    render(<SoundSettingsCard />);
    const master = screen.getByRole("switch", { name: "Sesleri aç" });
    expect(master.getAttribute("aria-checked")).toBe("true");

    fireEvent.click(screen.getByRole("switch", { name: "Gelen Mesajlar" }));
    expect(readSoundPrefs().events.inbox).toBe(false);

    fireEvent.change(screen.getByRole("slider", { name: "Ses düzeyi" }), { target: { value: "25" } });
    expect(readSoundPrefs().volume).toBe(0.25);
    expect(screen.getByText("%25")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Gelen Mesajlar: sesi şimdi dinle" }));
    expect(playSound).toHaveBeenCalledWith("ring", { force: true });
    fireEvent.click(screen.getByRole("button", { name: "Widget: yeni günün verisi: sesi şimdi dinle" }));
    expect(playSound).toHaveBeenCalledWith("success", { force: true });

    fireEvent.click(master);
    expect(readSoundPrefs().enabled).toBe(false);
    expect(screen.getByText("Sesler kapalı: hiçbir olay ses çalmaz.")).toBeTruthy();
    expect((screen.getByRole("switch", { name: "Uygulamalar" }) as HTMLButtonElement).disabled).toBe(true);
    expect(JSON.parse(window.localStorage.getItem(SOUND_PREFS_KEY) ?? "{}")).toEqual({
      enabled: false,
      volume: 0.25,
      events: { ...DEFAULT_SOUND_PREFS.events, inbox: false },
    });
  });
});
