// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Çekirdek bağlantısı: kabuktan uç noktayı alır, olay akışını dinler, sorguları tazeler.
 * Sunucuya bağlıyken (remote/web) olay akışı ve sorgular yalnızca giriş yapıldıktan sonra çalışır (authed).
 */
import { useQueryClient } from "@tanstack/react-query";
import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { type CoreState, getBridge, type ShellBridge } from "@/bridge/shell";
import { setEndpoint, setUnauthorizedHandler, streamEvents } from "./client";
import { createBatcher, createEventHandler } from "./liveEvents";

interface CoreContextValue {
  core: CoreState;
  bridge: ShellBridge | null;
  online: boolean;
  /** Canlı olay akışı bağlı mı? Kopuksa ekrandaki veriler kendiliğinden tazelenmez (yeniden bağlanılıyor). */
  live: boolean;
  /** Sorgular ve olay akışı çalışabilir mi (yerel çekirdekte hemen; sunucuda giriş + 2FA sonrası). */
  authed: boolean;
  setAuthed: (v: boolean) => void;
  /** Masaüstünden uzak sunucuya: oturum belirtecini değiştirir (persist: Kimlik Bilgisi Yöneticisi'ne yaz). */
  setSessionToken: (token: string | null, persist: boolean) => Promise<void>;
}

const CoreContext = createContext<CoreContextValue>({
  core: { state: "starting" },
  bridge: null,
  online: true,
  live: true,
  authed: false,
  setAuthed: () => undefined,
  setSessionToken: async () => undefined,
});

export const useCore = () => useContext(CoreContext);

/** Uygulama bu kadar süre arka planda/odak dışında kaldıysa dönüşte açık ekranın verisi yenilenir. */
const AWAY_MS = 3 * 60_000;
/** Olay akışı bu süreden uzun kopuk kalırsa üst çubukta "canlı bağlantı yok" görünür (kısa yeniden bağlanmalar değil). */
const LIVE_DOWN_GRACE_MS = 5000;

export function CoreProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const [bridge, setBridge] = useState<ShellBridge | null>(null);
  const [core, setCore] = useState<CoreState>({ state: "starting" });
  const [online, setOnline] = useState(true);
  const [live, setLive] = useState(true);
  const [authed, setAuthed] = useState(false);
  const bridgeRef = useRef<ShellBridge | null>(null);
  const coreRef = useRef<CoreState>(core);

  useEffect(() => {
    let off = () => undefined as void;
    void getBridge().then((b) => {
      bridgeRef.current = b;
      setBridge(b);
      off = b.core((s) => {
        setEndpoint(s.state === "ready" ? s.endpoint : null);
        coreRef.current = s;
        setCore(s);
      });
    });
    return () => off();
  }, []);

  // Oturum düşerse (başka cihazdan kapatıldı, süresi doldu) arayüz giriş ekranına döner.
  useEffect(() => {
    setUnauthorizedHandler(() => {
      setAuthed(false);
      void qc.invalidateQueries({ queryKey: ["me"] });
    });
    return () => setUnauthorizedHandler(null);
  }, [qc]);

  const setSessionToken = useCallback(async (token: string | null, persist: boolean) => {
    const current = coreRef.current;
    if (current.state !== "ready" || current.endpoint.kind !== "remote") return;
    const endpoint = { ...current.endpoint, token };
    const next: CoreState = { ...current, endpoint };
    setEndpoint(endpoint);
    coreRef.current = next;
    setCore(next);
    const b = bridgeRef.current;
    if (!b) return;
    if (token && persist) await b.session.save(endpoint.baseUrl, token);
    if (!token) await b.session.clear(endpoint.baseUrl);
  }, []);

  // Olay akışı: hazır olunca bağlan, koparsa (ya da bekçi sessizlik görürse) kademeli bekleyerek yeniden dene.
  useEffect(() => {
    if (core.state !== "ready" || !authed) return;
    const ctrl = new AbortController();
    let delay = 1000;
    let downTimer: ReturnType<typeof setTimeout> | null = null;
    const batch = createBatcher(qc);
    const handle = createEventHandler(qc, {
      invalidate: batch.invalidate,
      setOnline,
      notify: (title, body) => void bridgeRef.current?.notify(title, body),
      onHello: () => {
        delay = 1000;
        if (downTimer) clearTimeout(downTimer);
        downTimer = null;
        setLive(true);
      },
    });
    const dropped = () => {
      downTimer ??= setTimeout(() => setLive(false), LIVE_DOWN_GRACE_MS);
    };

    // Uzun süre arka planda kalan pencere (simge durumu, tepsi, başka uygulama) dönüşte yenilenir; kısa geçişlerde
    // istek atılmaz (genel refetchOnWindowFocus kapalı kalır).
    let awayAt: number | null = document.visibilityState === "hidden" ? Date.now() : null;
    const away = () => {
      awayAt ??= Date.now();
    };
    const back = () => {
      if (document.visibilityState === "hidden") return;
      if (awayAt !== null && Date.now() - awayAt > AWAY_MS) batch.invalidate();
      awayAt = null;
    };
    const onVisibility = () => (document.visibilityState === "hidden" ? away() : back());
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("blur", away);
    window.addEventListener("focus", back);

    const loop = async () => {
      while (!ctrl.signal.aborted) {
        try {
          await streamEvents(handle, ctrl.signal);
        } catch {
          /* çekirdek yeniden başlıyor ya da sunucuya ulaşılamıyor olabilir */
        }
        if (ctrl.signal.aborted) return;
        dropped();
        await new Promise((r) => setTimeout(r, delay));
        delay = Math.min(delay * 2, 15000);
      }
    };
    void loop();
    return () => {
      ctrl.abort();
      batch.dispose();
      if (downTimer) clearTimeout(downTimer);
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("blur", away);
      window.removeEventListener("focus", back);
    };
  }, [core, authed, qc]);

  const value = useMemo(
    () => ({ core, bridge, online, live, authed, setAuthed, setSessionToken }),
    [core, bridge, online, live, authed, setSessionToken],
  );
  return <CoreContext.Provider value={value}>{children}</CoreContext.Provider>;
}

/** Masaüstünde yerel çekirdeğin uç noktası (uzak sunucuya bağlıyken de); tarayıcıda null. */
export function useLocalCore(): CoreState | null {
  const { bridge, core } = useCore();
  const [local, setLocal] = useState<CoreState | null>(null);
  const isLocal = core.state === "ready" && core.endpoint.kind === "local";
  useEffect(() => {
    if (!bridge?.localCore || isLocal) return;
    return bridge.localCore(setLocal);
  }, [bridge, isLocal]);
  if (isLocal) return core;
  return local;
}
