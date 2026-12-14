// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Çekirdek HTTP istemcisi. Uç nokta CoreProvider tarafından ayarlanır.
 * - Belirteçli bağlantı (yerel çekirdek, masaüstünden uzak sunucu): Authorization: Bearer; çerez gönderilmez.
 * - Çerezli bağlantı (sunucunun web arayüzü): aynı köken çerezi + her istekte 'X-PCC-Request: 1' (CSRF koruması).
 */
import type { CoreEndpoint } from "@/bridge/shell";
import { LANG } from "@/i18n/lang";
import { tr } from "@/i18n/tr";
import type { CoreEvent } from "./types";

let endpoint: CoreEndpoint | null = null;
let onUnauthorized: (() => void) | null = null;

export function setEndpoint(e: CoreEndpoint | null): void {
  endpoint = e;
}

export function getEndpoint(): CoreEndpoint | null {
  return endpoint;
}

/** Oturum düştüğünde (401) çağrılır: arayüz giriş ekranına döner. */
export function setUnauthorizedHandler(fn: (() => void) | null): void {
  onUnauthorized = fn;
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public problems: string[] = [],
  ) {
    super(message);
  }
}

/** Sorgu yeniden denemesi: istemci hatası (404, 403, 422…) aynı yanıtı döneceği için denenmez; "bulunamadı" ekranı
 * gecikmeden görünür. Ağ hatası, 5xx, 408 ve 429 bir kez daha denenir. */
export function retryQuery(failureCount: number, error: unknown): boolean {
  if (failureCount >= 1) return false;
  if (!(error instanceof ApiError)) return true;
  return !(error.status >= 400 && error.status < 500 && error.status !== 408 && error.status !== 429);
}

interface ApiInit {
  method?: string;
  body?: unknown;
  signal?: AbortSignal;
  accept?: string;
  /** Yanıt JSON olarak ayrıştırılmaz, düz metin döner (ör. sayfa sürümünün HTML'i). */
  raw?: boolean;
}

/** İstek seçenekleri (başlıklar ve çerez kipi) — testler de bunu doğrular. */
export function requestInit(ep: CoreEndpoint, init: ApiInit = {}): RequestInit {
  const headers: Record<string, string> = {};
  if (ep.token) headers.Authorization = `Bearer ${ep.token}`;
  else headers["X-PCC-Request"] = "1";
  if (init.body !== undefined) headers["Content-Type"] = "application/json";
  if (init.accept) headers.Accept = init.accept;
  // Faz 92: çekirdek kullanıcı metinlerini bu dilde döndürür (standart başlık; CORS ön denetimi gerektirmez).
  headers["Accept-Language"] = LANG;
  return {
    method: init.method ?? "GET",
    headers,
    body: init.body !== undefined ? JSON.stringify(init.body) : undefined,
    signal: init.signal,
    credentials: ep.token ? "omit" : "same-origin",
  };
}

/** Belirli bir uç noktaya istek (ör. uzak sunucuya bağlıyken yerel çekirdeğe). */
export async function apiAt<T>(ep: CoreEndpoint, path: string, init: ApiInit = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${ep.baseUrl}${path}`, requestInit(ep, init));
  } catch {
    throw new ApiError(0, ep.kind === "local" ? tr.errors.network : tr.errors.serverNetwork);
  }
  const text = await res.text();
  if (init.raw && res.ok) return text as T;
  let data: unknown = null;
  try {
    data = text ? (JSON.parse(text) as unknown) : null;
  } catch {
    data = null;
  }
  if (!res.ok) {
    const d = (data ?? {}) as { detail?: unknown; problems?: string[] };
    // FastAPI'nin tanımsız yol yanıtı ("Not Found"/"Method Not Allowed") İngilizcedir: çoğunlukla sunucu bu sürümün
    // uç noktasını henüz tanımıyordur (yeni sürüm dağıtılmamış).
    const unknownRoute = (res.status === 404 && d.detail === "Not Found") || (res.status === 405 && d.detail === "Method Not Allowed");
    const detail = unknownRoute ? tr.errors.unknownRoute
      : typeof d.detail === "string" ? d.detail : res.status === 429 ? tr.errors.rateLimited : tr.errors.generic;
    throw new ApiError(res.status, detail, d.problems ?? []);
  }
  return data as T;
}

export async function api<T>(path: string, init: ApiInit = {}): Promise<T> {
  const ep = endpoint;
  if (!ep) throw new ApiError(0, tr.errors.network);
  try {
    return await apiAt<T>(ep, path, init);
  } catch (e) {
    if (e instanceof ApiError && e.status === 401 && ep.kind !== "local" && !path.startsWith("/api/auth/login")) {
      onUnauthorized?.();
    }
    throw e;
  }
}

export const get = <T>(path: string, signal?: AbortSignal) => api<T>(path, { signal });
export const getText = (path: string) => api<string>(path, { raw: true, accept: "text/plain" });
export const post = <T>(path: string, body?: unknown) => api<T>(path, { method: "POST", body: body ?? {} });
export const patch = <T>(path: string, body: unknown) => api<T>(path, { method: "PATCH", body });
export const put = <T>(path: string, body: unknown) => api<T>(path, { method: "PUT", body });
export const del = <T>(path: string) => api<T>(path, { method: "DELETE" });

/** Olay akışı bu kadar süre hiç veri (olay ya da çekirdeğin 15 sn'lik `: ping` nabzı) getirmezse kopmuş sayılır. */
export const STREAM_IDLE_MS = 45_000;

interface StreamOptions {
  /** Bağlantı kuruldu (yanıt başlıkları geldi). */
  onOpen?: () => void;
  /** Sessizlik sınırı (ms); testler kısaltır. */
  idleMs?: number;
}

/**
 * SSE akışı fetch ile okunur (EventSource özel başlık gönderemez; belirteç URL'ye yazılmaz).
 * Bekçi: her gelen parça (olay ya da `: ping`) nabız sayılır; `idleMs` boyunca hiçbir şey gelmezse (uyku sonrası
 * yarı açık TCP, vekil sunucu bağlantıyı sessizce düşürdü) akış kesilir ve döner — çağıran taraf yeniden bağlanır.
 * Bağlanma (yanıt başlıkları) da aynı süreyle sınırlıdır.
 */
export async function streamEvents(onEvent: (e: CoreEvent) => void, signal: AbortSignal, opts: StreamOptions = {}): Promise<void> {
  const ep = endpoint;
  if (!ep) throw new ApiError(0, tr.errors.network);
  const idleMs = opts.idleMs ?? STREAM_IDLE_MS;
  const inner = new AbortController();
  const stop = () => inner.abort();
  if (signal.aborted) return;
  signal.addEventListener("abort", stop, { once: true });
  let lastBeat = Date.now();
  let idle = false;
  const watchdog = setInterval(() => {
    if (Date.now() - lastBeat > idleMs) {
      idle = true;
      inner.abort();
    }
  }, Math.max(50, Math.min(5000, Math.floor(idleMs / 3))));
  try {
    let res: Response;
    try {
      res = await fetch(`${ep.baseUrl}/api/events`, requestInit(ep, { signal: inner.signal, accept: "text/event-stream" }));
    } catch (e) {
      if (idle || signal.aborted) return;
      throw e;
    }
    if (!res.ok || !res.body) {
      if (res.status === 401 && ep.kind !== "local") onUnauthorized?.();
      throw new ApiError(res.status, tr.errors.network);
    }
    lastBeat = Date.now();
    opts.onOpen?.();
    const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = "";
    for (;;) {
      let chunk: ReadableStreamReadResult<string>;
      try {
        chunk = await reader.read();
      } catch (e) {
        if (idle || signal.aborted) return;
        throw e;
      }
      const { value, done } = chunk;
      if (done) return;
      lastBeat = Date.now();
      buffer += value;
      let idx: number;
      while ((idx = buffer.indexOf("\n\n")) >= 0) {
        const block = buffer.slice(0, idx);
        buffer = buffer.slice(idx + 2);
        const dataLine = block.split("\n").find((l) => l.startsWith("data: "));
        if (dataLine) {
          try {
            onEvent(JSON.parse(dataLine.slice(6)) as CoreEvent);
          } catch {
            /* bozuk satır yok sayılır */
          }
        }
      }
    }
  } finally {
    clearInterval(watchdog);
    signal.removeEventListener("abort", stop);
    inner.abort();
  }
}
