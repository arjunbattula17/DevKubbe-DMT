// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Faz 64: ses motoru — tercih okuma/yazma, bozuk depolama, sessiz saat, jsdom'da (AudioContext yok) çökmeme. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  DEFAULT_SOUND_PREFS,
  isQuietTime,
  isRinging,
  parseSoundPrefs,
  playEventSound,
  playSound,
  readSoundPrefs,
  resetSoundEngineForTests,
  setQuietHours,
  SOUND_PREFS_KEY,
  soundSupported,
  stopRing,
  subscribeSoundPrefs,
  trMinuteOfDay,
  writeSoundPrefs,
} from "./sounds";

/** Sayılan sahte Web Audio: her osilatör ve kazanç düğümü kaydedilir. */
class FakeParam {
  setValueAtTime = vi.fn();
  linearRampToValueAtTime = vi.fn();
  exponentialRampToValueAtTime = vi.fn();
  cancelScheduledValues = vi.fn();
}
const made = { oscillators: 0, contexts: 0 };
class FakeContext {
  state = "running";
  currentTime = 0;
  destination = {};
  constructor() {
    made.contexts += 1;
  }
  resume = vi.fn(() => Promise.resolve());
  createOscillator() {
    made.oscillators += 1;
    return { type: "sine", frequency: new FakeParam(), connect: vi.fn(), start: vi.fn(), stop: vi.fn() };
  }
  createGain() {
    return { gain: new FakeParam(), connect: vi.fn(), disconnect: vi.fn() };
  }
  createBiquadFilter() {
    return { type: "lowpass", frequency: new FakeParam(), connect: vi.fn() };
  }
}

beforeEach(() => {
  window.localStorage.clear();
  resetSoundEngineForTests();
  made.oscillators = 0;
  made.contexts = 0;
});

afterEach(() => {
  resetSoundEngineForTests();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("tercihler", () => {
  it("varsayılan: açık, %60, tüm olaylar açık", () => {
    expect(readSoundPrefs()).toEqual(DEFAULT_SOUND_PREFS);
  });

  it("yazılan tercih okunur, aynı değer için aynı nesne döner ve abonelere haber verilir", () => {
    const cb = vi.fn();
    const off = subscribeSoundPrefs(cb);
    writeSoundPrefs({ enabled: false, volume: 0.3, events: { ...DEFAULT_SOUND_PREFS.events, inbox: false } });
    expect(cb).toHaveBeenCalledTimes(1);
    const a = readSoundPrefs();
    expect(a).toEqual({ enabled: false, volume: 0.3, events: { ...DEFAULT_SOUND_PREFS.events, inbox: false } });
    expect(readSoundPrefs()).toBe(a);
    expect(JSON.parse(window.localStorage.getItem(SOUND_PREFS_KEY) ?? "{}")).toMatchObject({ enabled: false, volume: 0.3 });
    off();
    writeSoundPrefs(DEFAULT_SOUND_PREFS);
    expect(cb).toHaveBeenCalledTimes(1);
  });

  it("bozuk ya da yanlış türde değer varsayılana döner; ses düzeyi 0–1 aralığına sıkıştırılır", () => {
    expect(parseSoundPrefs("{bozuk")).toEqual(DEFAULT_SOUND_PREFS);
    expect(parseSoundPrefs("[1,2]")).toEqual(DEFAULT_SOUND_PREFS);
    expect(parseSoundPrefs("null")).toEqual(DEFAULT_SOUND_PREFS);
    expect(parseSoundPrefs('{"enabled":"evet","volume":"yüksek","events":{"inbox":1,"apps":false}}')).toEqual({
      ...DEFAULT_SOUND_PREFS,
      events: { ...DEFAULT_SOUND_PREFS.events, inbox: true, apps: false },
    });
    expect(parseSoundPrefs('{"volume":7}').volume).toBe(1);
    expect(parseSoundPrefs('{"volume":-2}').volume).toBe(0);
    window.localStorage.setItem(SOUND_PREFS_KEY, "}}}");
    expect(readSoundPrefs()).toEqual(DEFAULT_SOUND_PREFS);
  });

  it("depolama erişimi hata verirse çökmez", () => {
    const get = vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("kapalı");
    });
    const set = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("dolu");
    });
    expect(readSoundPrefs()).toEqual(DEFAULT_SOUND_PREFS);
    expect(() => writeSoundPrefs(DEFAULT_SOUND_PREFS)).not.toThrow();
    get.mockRestore();
    set.mockRestore();
  });
});

describe("sessiz saatler (Türkiye saati)", () => {
  // 2026-11-06 21:30Z = 00:30 TR; 06:00Z = 09:00 TR.
  const night = new Date("2026-11-06T21:30:00Z");
  const morning = new Date("2026-11-06T06:00:00Z");

  it("gece yarısını aşan pencere", () => {
    expect(trMinuteOfDay(night)).toBe(30);
    const q = { enabled: true, start: "23:00", end: "08:00" };
    expect(isQuietTime(q, night)).toBe(true);
    expect(isQuietTime(q, morning)).toBe(false);
  });

  it("aynı gün penceresi, kapalı ayar, bozuk saat", () => {
    expect(isQuietTime({ enabled: true, start: "08:30", end: "10:00" }, morning)).toBe(true);
    expect(isQuietTime({ enabled: false, start: "08:30", end: "10:00" }, morning)).toBe(false);
    expect(isQuietTime({ enabled: true, start: "sabah", end: "10:00" }, morning)).toBe(false);
    expect(isQuietTime(null, morning)).toBe(false);
    expect(isQuietTime({ enabled: true, start: "09:00", end: "09:00" }, night)).toBe(true); // tüm gün
  });
});

describe("ses motoru", () => {
  it("jsdom'da (AudioContext yok) hiçbir şey çalmaz ve hata fırlatmaz", () => {
    expect(soundSupported()).toBe(false);
    expect(playSound("success")).toBe(false);
    expect(playSound("ring", { force: true })).toBe(false);
    expect(playEventSound("inbox")).toBe(false);
    expect(() => stopRing()).not.toThrow();
  });

  it("bağlam oluşturulamazsa sessizce geçer", () => {
    vi.stubGlobal("AudioContext", class {
      constructor() {
        throw new Error("izin yok");
      }
    });
    expect(playSound("notify")).toBe(false);
  });

  it("sentezlenmiş sesler çalar; bağlam tembel ve tek kez oluşturulur", () => {
    vi.stubGlobal("AudioContext", FakeContext);
    expect(made.contexts).toBe(0);
    expect(playSound("success")).toBe(true);
    expect(playSound("notify")).toBe(true);
    expect(playSound("alert")).toBe(true);
    expect(made.contexts).toBe(1);
    expect(made.oscillators).toBeGreaterThan(5);
  });

  it("Faz 66 sesleri (fırlatma, siren, sinyal, tamamlandı) çalar; her olayın varsayılan sesi tanımlı", () => {
    vi.stubGlobal("AudioContext", FakeContext);
    for (const name of ["launch", "siren", "ping", "complete"] as const) expect(playSound(name)).toBe(true);
    expect(made.oscillators).toBeGreaterThan(8);
    expect(playEventSound("deploy")).toBe(true);
    expect(playEventSound("siteAlert")).toBe(true);
    vi.unstubAllGlobals();
  });

  it("ana anahtar, olay anahtarı, ses düzeyi 0 ve sessiz saat tetiklenen sesi susturur; Dene (force) yine çalar", () => {
    vi.stubGlobal("AudioContext", FakeContext);
    writeSoundPrefs({ ...DEFAULT_SOUND_PREFS, enabled: false });
    expect(playEventSound("apps")).toBe(false);
    expect(playSound("notify", { force: true })).toBe(true);

    writeSoundPrefs({ ...DEFAULT_SOUND_PREFS, events: { ...DEFAULT_SOUND_PREFS.events, apps: false } });
    expect(playEventSound("apps")).toBe(false);
    expect(playEventSound("widgetDay")).toBe(true);

    writeSoundPrefs(DEFAULT_SOUND_PREFS);
    setQuietHours({ enabled: true, start: "00:00", end: "00:00" });
    expect(playEventSound("widgetDay")).toBe(false);
    expect(playSound("success", { force: true })).toBe(true);
    setQuietHours(null);

    writeSoundPrefs({ ...DEFAULT_SOUND_PREFS, volume: 0 });
    expect(playEventSound("widgetDay")).toBe(false);
  });

  it("zil ≤4 sn sürer; çalarken ikinci zil ve diğer sesler çalmaz; tıklama ya da pencere odağı keser", () => {
    vi.useFakeTimers();
    vi.stubGlobal("AudioContext", FakeContext);
    expect(playSound("ring")).toBe(true);
    expect(isRinging()).toBe(true);
    expect(playSound("ring")).toBe(false);
    expect(playSound("notify")).toBe(false);
    window.dispatchEvent(new Event("pointerdown"));
    expect(isRinging()).toBe(false);

    expect(playSound("ring")).toBe(true);
    window.dispatchEvent(new Event("focus"));
    expect(isRinging()).toBe(false);

    expect(playSound("ring")).toBe(true);
    vi.advanceTimersByTime(4000);
    expect(isRinging()).toBe(false);

    expect(playSound("ring")).toBe(true);
    stopRing();
    expect(isRinging()).toBe(false);
  });
});
