// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Sesle yazma: WAV başlığı ve mikrofon düğmesinin akışı (kurulu değilse kurulum, kurulunca kaydet → çevir → yapıştır). */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { tr } from "@/i18n/tr";
import { encodeWav, normalize } from "./voice";

const t = tr.terminal.voice;
const EP = { baseUrl: "http://127.0.0.1:5000", token: "abc", kind: "local" as const };

const rec = vi.hoisted(() => ({ stop: vi.fn(), cancel: vi.fn(), level: vi.fn(() => 0.3) }));
vi.mock("./voice", async (orig) => ({
  ...(await orig<typeof import("./voice")>()),
  startRecording: vi.fn(async () => rec),
}));

function stubFetch(state: "missing" | "ready", text = "merhaba dünya") {
  const calls: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (input: string, init?: RequestInit) => {
    const url = String(input);
    calls.push(`${init?.method ?? "GET"} ${url.replace(EP.baseUrl, "")}`);
    if (url.endsWith("/api/terminal/speech"))
      return Response.json({ available: true, state, model: state === "ready" ? "turbo" : null, size_bytes: 1.6e9, downloaded_bytes: null,
        error: null, loaded: false, languages: [], target: "turbo", downloading: false,
        models: [{ id: "turbo", installed: state === "ready", size_bytes: 1.6e9 }, { id: "small", installed: false, size_bytes: 486e6 }] });
    if (url.includes("/speech/transcribe")) return Response.json({ text, language: "tr", seconds: 2, elapsed_ms: 900 });
    return Response.json({ detail: "yok" }, { status: 404 });
  }));
  return calls;
}

/** Durum sorgusunun yanıtı bileşene ulaşsın (ulaşmadan basılırsa kurulum penceresi açılır). */
const settle = () => act(() => new Promise((r) => setTimeout(r, 30)));

async function renderButton() {
  const { VoiceButton } = await import("./VoiceButton");
  const onText = vi.fn();
  const onNote = vi.fn();
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><VoiceButton ep={EP} onText={onText} onNote={onNote} /></QueryClientProvider>);
  return { onText, onNote };
}

// jsdom'da <dialog> yöntemleri yok: açık/kapalı yalnız özniteliğe yazılır.
beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function showModal(this: HTMLDialogElement) { this.setAttribute("open", ""); };
  HTMLDialogElement.prototype.close = function close(this: HTMLDialogElement) { this.removeAttribute("open"); };
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

describe("sesle yazma", () => {
  it("WAV başlığı 16 kHz, tek kanal, 16 bit; örnekler kırpılır", async () => {
    const blob = encodeWav(new Float32Array([0, 1, -1, 2]));
    const v = new DataView(await blob.arrayBuffer());
    expect(blob.size).toBe(44 + 8);
    expect(v.getUint32(24, true)).toBe(16000);
    expect(v.getUint16(22, true)).toBe(1);
    expect(v.getUint16(34, true)).toBe(16);
    expect(v.getInt16(46, true)).toBe(32767);
    expect(v.getInt16(48, true)).toBe(-32768);
    expect(v.getInt16(50, true)).toBe(32767);
  });

  it("kısık kayıt yükseltilir; tek çıtırtı engellemez, sessizlik yükseltilmez", () => {
    const quiet = new Float32Array(16000).map((_, i) => 0.05 * Math.sin(i / 5));
    quiet[3] = 1;
    const out = normalize(quiet);
    expect(Math.max(...out.slice(100).map(Math.abs))).toBeGreaterThan(0.35);
    expect(Math.max(...out.map(Math.abs))).toBeLessThanOrEqual(1);
    const silence = new Float32Array(1000).fill(0.001);
    expect(normalize(silence)).toBe(silence);
  });

  it("model kurulu değilse mikrofon kurulum penceresini açar, kayıt başlamaz", async () => {
    stubFetch("missing");
    await renderButton();
    const btn = await screen.findByRole("button", { name: t.start });
    await waitFor(() => expect(vi.mocked(fetch)).toHaveBeenCalled());
    await act(async () => fireEvent.click(btn));
    // İki model sunulur; önerilen (doğru) model ilk sırada.
    const installs = await screen.findAllByRole("button", { name: t.install });
    expect(installs).toHaveLength(2);
    expect(screen.getByText(t.models.turbo!.name)).toBeTruthy();
    const { startRecording } = await import("./voice");
    expect(vi.mocked(startRecording)).not.toHaveBeenCalled();
  });

  it("kurulunca: bas → dinliyor → bas → çevrilen metin yazma satırına (Enter yok)", async () => {
    const calls = stubFetch("ready");
    rec.stop.mockResolvedValue(encodeWav(new Float32Array(16000)));
    const { onText, onNote } = await renderButton();
    await waitFor(() => expect(calls.some((c) => c.endsWith("/api/terminal/speech"))).toBe(true));
    await settle();
    await act(async () => fireEvent.click(screen.getByRole("button", { name: t.start })));
    expect(await screen.findByText(/DİNLİYOR/)).toBeTruthy();
    await act(async () => fireEvent.click(screen.getByRole("button", { name: t.stop })));
    await waitFor(() => expect(onText).toHaveBeenCalledWith("merhaba dünya"));
    expect(onNote).toHaveBeenCalledWith(t.inserted);
    expect(calls).toContain("POST /api/terminal/speech/transcribe?lang=tr");
  });

  it("Esc kaydı iptal eder: ses gönderilmez", async () => {
    const calls = stubFetch("ready");
    rec.cancel.mockClear();
    await renderButton();
    await waitFor(() => expect(calls.length).toBeGreaterThan(0));
    await settle();
    await act(async () => fireEvent.click(screen.getByRole("button", { name: t.start })));
    await screen.findByText(/DİNLİYOR/);
    await act(async () => fireEvent.keyDown(window, { key: "Escape" }));
    expect(rec.cancel).toHaveBeenCalled();
    expect(calls.some((c) => c.includes("transcribe"))).toBe(false);
  });
});
