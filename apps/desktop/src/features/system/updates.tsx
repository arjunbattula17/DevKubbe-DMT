// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Faz 52: uygulama içi güncelleme — "yeni sürüm var" şeridi, "Güncelle" düğmesi ve yöneticinin bu bilgisayardan
 * derlenen paketi sunucuya göndermesi. Kurulumu kabuk yapar (imza doğrulaması src-tauri update.rs). */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, CheckCircle2, Download, Upload, X } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { ApiError, apiAt, get } from "@/api/client";
import type { CoreEndpoint } from "@/bridge/shell";
import { useCore, useLocalCore } from "@/api/core";
import type { PublicUpdateStatus, UpdateInfo, UpdateOutbox } from "@/api/types";
import { isAdmin, useAuth } from "@/features/auth/context";
import { SyncOverlay } from "@/components/SyncLoader";
import { Button, ErrorNote, Field, Input } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { PUBLIC_UPDATE_CONFIGURED, PUBLIC_UPDATE_GITHUB, PUBLIC_UPDATE_URL } from "@/lib/updateSource";
import { APP_VERSION, isOlder } from "@/lib/version";

const s = tr.settings;

/** Bağlı olunan merkezi DevKubbe sunucusundaki paket (yalnız sunucu kipinde). */
export function useServerUpdateInfo() {
  const auth = useAuth();
  return useQuery({
    queryKey: ["updates"],
    queryFn: ({ signal }) => get<UpdateInfo>("/api/updates/latest", signal),
    enabled: auth.server,
    staleTime: 300_000,
    refetchInterval: 30 * 60_000,
  });
}

/** Faz 83: herkese açık güncelleme sunucusundaki paket. Giriş istemez; yerel kipte de çalışır. Yalnız masaüstü
 * kabuğunda sorulur (tarayıcı sürümü uygulama içinden güncellenmez). */
export function usePublicUpdateInfo() {
  const { bridge } = useCore();
  return useQuery({
    queryKey: ["updates", "public"],
    queryFn: async ({ signal }): Promise<UpdateInfo> => {
      if (PUBLIC_UPDATE_GITHUB && bridge) {
        // GitHub Releases: latest.json'u kabuk okur (yönlendirme CORS başlığı taşımaz); null = daha yeni sürüm yok.
        const found = await bridge.updates.checkPublic();
        const base = { current: APP_VERSION, min_client_version: "0.0.0", source: "public" as const };
        return found
          ? { ...base, available: true, version: found.version, file: `DevKubbe-Setup-${found.version}.exe`,
              notes: found.notes ?? undefined,
              pub_date: found.pub_date ?? undefined, signature: found.signature }
          : { ...base, available: false };
      }
      const res = await fetch(`${PUBLIC_UPDATE_URL}/api/updates/latest`, { signal, cache: "no-store" });
      if (!res.ok) throw new ApiError(res.status, tr.errors.generic);
      const body = (await res.json()) as Partial<UpdateInfo>;
      return { current: APP_VERSION, min_client_version: "0.0.0", available: false, ...body, source: "public" };
    },
    enabled: PUBLIC_UPDATE_CONFIGURED && !!bridge?.updates.supported,
    staleTime: 300_000,
    refetchInterval: 30 * 60_000,
    retry: 1,
  });
}

/** İki kaynaktan hangisinin paketi gösterilir: yayında olan en yeni sürüm; eşitse merkezi sunucu. Hiçbirinde paket
 * yoksa nedeni olan kayıt (merkezi sunucu önce). */
export function pickUpdate(server: UpdateInfo | undefined, pub: UpdateInfo | undefined): UpdateInfo | undefined {
  const offered = [server, pub].filter((i): i is UpdateInfo => !!i?.available && !!i.version);
  if (offered.length === 0) return server ?? pub;
  const best = offered.reduce((a, b) => (isOlder(a.version, b.version) ? b : a));
  const min = [server?.min_client_version, pub?.min_client_version].reduce((a, b) => (isOlder(a, b) ? (b ?? a) : a));
  return { ...best, min_client_version: min ?? best.min_client_version };
}

/** Bu uygulamanın görebildiği en yeni paket (merkezi sunucu ve/veya herkese açık sunucu). */
export function useUpdateInfo(): { data: UpdateInfo | undefined; error: Error | null; isLoading: boolean } {
  const server = useServerUpdateInfo();
  const pub = usePublicUpdateInfo();
  const data = pickUpdate(server.data, pub.data);
  return {
    data,
    error: data?.available ? null : ((server.error ?? pub.error) as Error | null),
    isLoading: server.isLoading || pub.isLoading,
  };
}

/** Sunucuda bu uygulamadan yeni, imzalı bir sürüm varsa onun numarası. */
export function useUpdateOffer(): { version: string | null; info: UpdateInfo | undefined } {
  const info = useUpdateInfo().data;
  const newer = !!info?.available && !!info.version && !!info.signature && isOlder(APP_VERSION, info.version);
  return { version: newer ? (info?.version ?? null) : null, info };
}

export function useInstallUpdate() {
  const { bridge } = useCore();
  return useMutation({
    mutationFn: async () => {
      if (!bridge?.updates.supported) throw new Error(tr.errors.generic);
      await bridge.updates.install();
    },
  });
}

export function InstallButton({ size }: { size?: "sm" }) {
  const install = useInstallUpdate();
  return (
    <div className="space-y-1">
      <Button size={size} variant="primary" icon={<Download className="size-4" />} title={s.updatesInstallHint}
        busy={install.isPending} onClick={() => install.mutate()}>
        {s.updatesInstall}
      </Button>
      {install.isPending && <p className="text-xs text-muted">{s.updatesInstalling}</p>}
      {/* Kurulum boyunca ekranın üstünde aktarım animasyonu (uygulama kendiliğinden kapanıp açılır). */}
      <SyncOverlay open={install.isPending} title={tr.sync.installTitle} hint={s.updatesInstalling} />
      <ErrorNote error={install.error} />
    </div>
  );
}

type UpdateTone = "new" | "done" | "warn";

/** Sağ altta yüzen güncelleme paneli (HUD kartı, Orbiterm panel açılışıyla gelir). Şerit yerine kullanılır. */
function UpdateCard({ tone, icon, kicker, title, from, to, notes, children, onClose }: {
  tone: UpdateTone;
  icon: ReactNode;
  kicker: string;
  title: string;
  from?: string | null;
  to?: string;
  notes?: string | null;
  children?: ReactNode;
  onClose?: () => void;
}) {
  return (
    <section className={`hud-upd hud-upd-${tone}`} role="status" aria-live="polite">
      <span className="hud-upd-scan" aria-hidden />
      <header className="hud-upd-head">
        <span className="hud-upd-icon">{icon}</span>
        <span className="hud-upd-kicker">{kicker}</span>
        {onClose && (
          <button type="button" className="hud-upd-x" aria-label={s.updateToast.close} title={s.updateToast.close}
            onClick={onClose}>
            <X className="size-3.5" />
          </button>
        )}
      </header>
      <div className="hud-upd-title">{title}</div>
      {to && (
        <div className="hud-upd-ver">
          {from && <span className="hud-upd-from">{from}</span>}
          {from && <ArrowRight className="size-3.5" aria-hidden />}
          <span className="hud-upd-to">{to}</span>
        </div>
      )}
      {notes && <p className="hud-upd-notes" title={notes}>{notes}</p>}
      {children && <div className="hud-upd-actions">{children}</div>}
    </section>
  );
}

/** Sağ alttaki güncelleme panellerinin yığını (yeni sürüm, güncellendi, gönderim hatası). */
export function UpdateToasts() {
  return (
    <div className="hud-upd-stack dark">
      <UpdatedNotice />
      <UpdateBanner />
      <AutoPublish />
    </div>
  );
}

/** Yeni sürüm yayınlanınca sağ altta görünür; "Sonra" o sürüm için bu oturumda gizler. */
export function UpdateBanner() {
  const { bridge } = useCore();
  const { version, info } = useUpdateOffer();
  const [hidden, setHidden] = useState(() => sessionStorage.getItem("pcc-guncelleme-sonra"));
  if (!version || !bridge?.updates.supported || hidden === version) return null;
  const later = () => {
    sessionStorage.setItem("pcc-guncelleme-sonra", version);
    setHidden(version);
  };
  return (
    <UpdateCard tone="new" icon={<Download className="size-4" />} kicker={s.updateToast.kickerNew}
      title={s.updatesBanner(version)} from={APP_VERSION} to={version} notes={info?.notes} onClose={later}>
      <InstallButton size="sm" />
      <Button size="sm" variant="ghost" onClick={later}>
        {s.updatesLater}
      </Button>
    </UpdateCard>
  );
}

/** Paketi bağlı DevKubbe sunucusuna yerel çekirdek gönderir (`/api/updates/outbox/send`): dosyayı diskten akıtır,
 * bağlantı koparsa/sunucu yeniden dağıtılırken yeniden dener ve sunucunun gerçek yanıtını Türkçe döndürür. 0.8.3'e
 * kadar arayüz 26 MB'ı WebView içinden yüklüyordu; kopmada yalnız "Failed to fetch" görünüyordu. Oturum belirteci
 * yalnız bu istekle yerel çekirdeğe gider; çekirdek saklamaz, loga yazmaz. */
async function send(local: CoreEndpoint, server: CoreEndpoint): Promise<void> {
  if (!server.token) throw new ApiError(401, s.publishNoSession);
  await apiAt(local, "/api/updates/outbox/send", { method: "POST", body: { server_url: server.baseUrl, token: server.token } });
}

/** Bu bilgisayarda `scripts\build-app.ps1` ile derlenen imzalı paket (yalnız yönetici, sunucuya bağlıyken) ve
 * onu sunucuya yükleyip yayınlayan işlem. Ayarlar kartı ile kendiliğinden gönderim aynı sorguyu paylaşır. */
function usePublisher() {
  const auth = useAuth();
  const { core } = useCore();
  const local = useLocalCore();
  const qc = useQueryClient();
  const lep = local?.state === "ready" ? local.endpoint : null;
  const sep = core.state === "ready" && core.endpoint.kind === "remote" ? core.endpoint : null;
  const ready = !!lep && !!sep && isAdmin(auth);
  const outbox = useQuery({
    queryKey: ["updates-outbox"],
    queryFn: ({ signal }) => apiAt<UpdateOutbox>(lep!, "/api/updates/outbox", { signal }),
    enabled: ready,
  });
  const publish = useMutation({
    mutationKey: ["updates-publish"],
    mutationFn: () => send(lep!, sep!),
    onSettled: () => void qc.invalidateQueries({ queryKey: ["updates"] }),
  });
  return { ready, outbox, publish };
}

/** Faz 62: yöneticinin bilgisayarı derlediği sürümle açılınca paket sunucuya kendiliğinden gönderilir. Yalnız bu
 * bilgisayarda kurulu (denenmiş) sürüm ve sunucudakinden yeniyse; bir oturumda bir kez denenir, olmazsa şerit
 * elle göndermeyi sunar. */
let autoTried: string | null = null;
let autoAttempts = 0;
/** Kendiliğinden gönderim olmazsa bu aralıkla yeniden denenir (oturumda en çok `AUTO_MAX` kez). */
const AUTO_RETRY_MS = 5 * 60_000;
const AUTO_MAX = 6;

export function AutoPublish() {
  const { ready, outbox, publish } = usePublisher();
  const server = useServerUpdateInfo();
  const box = outbox.data;
  const v = box?.available ? (box.version ?? "") : "";
  const due = ready && !!v && v === APP_VERSION && !!server.data
    && (!server.data.available || isOlder(server.data.version, v));
  // useMutation'ın döndürdüğü nesne her çizimde yenidir; yalnız `mutate` kararlıdır. Etkiler ona bağlanır: yoksa her
  // yeniden çizimde (sayfa değişimi, sorgu yenilemesi) 5 dakikalık yeniden deneme zamanlayıcısı baştan kurulurdu.
  const { mutate } = publish;
  useEffect(() => {
    if (!due || autoTried === v) return;
    autoTried = v;
    autoAttempts = 1;
    mutate();
  }, [due, v, mutate]);
  // Olmadıysa (sunucu yeniden dağıtılıyor, bağlantı koptu) birkaç dakika sonra kendiliğinden yeniden dener.
  const failed = publish.isError && due;
  useEffect(() => {
    if (!failed || autoAttempts >= AUTO_MAX) return;
    const timer = setTimeout(() => {
      autoAttempts += 1;
      mutate();
    }, AUTO_RETRY_MS);
    return () => clearTimeout(timer);
  }, [failed, mutate]);
  if (!publish.isError || !due) return null;
  return (
    <UpdateCard tone="warn" icon={<Upload className="size-4" />} kicker={s.updateToast.kickerPublish}
      title={s.publishAutoFailed(v)} to={v}>
      <div className="w-full"><ErrorNote error={publish.error} /></div>
      {autoAttempts < AUTO_MAX && <p className="w-full text-xs text-muted">{s.publishAutoRetry}</p>}
      <Button size="sm" variant="primary" busy={publish.isPending} onClick={() => publish.mutate()}>
        {s.publishSend}
      </Button>
    </UpdateCard>
  );
}

/** Faz 62: uygulama yeni sürümle ilk açıldığında "güncellendi" bildirimi (Windows bildirimi + şerit). Önceki sürüm
 * bu bilgisayarın tarayıcı deposunda tutulur; ilk kurulumda bildirim çıkmaz. */
const SEEN_KEY = "pcc-son-surum";
let updatedNotified = false;

export function UpdatedNotice() {
  const { bridge } = useCore();
  const notes = useUpdateInfo().data;
  const [prev] = useState(() => localStorage.getItem(SEEN_KEY));
  const [open, setOpen] = useState(() => !!prev && isOlder(prev, APP_VERSION));
  useEffect(() => {
    localStorage.setItem(SEEN_KEY, APP_VERSION);
    if (!open || updatedNotified || !bridge) return;
    updatedNotified = true;
    void bridge.notify(s.updatedToastTitle(APP_VERSION), prev ? `${prev} → ${APP_VERSION}` : undefined);
  }, [open, bridge, prev]);
  if (!open) return null;
  const text = notes?.version === APP_VERSION ? notes.notes : "";
  return (
    <UpdateCard tone="done" icon={<CheckCircle2 className="size-4" />} kicker={s.updateToast.kickerDone}
      title={s.updatedBanner(APP_VERSION)} from={prev} to={APP_VERSION} notes={text} onClose={() => setOpen(false)}>
      <Button size="sm" variant="primary" onClick={() => setOpen(false)}>
        {s.updatedOk}
      </Button>
    </UpdateCard>
  );
}

/** Yönetici: bu bilgisayarda `scripts\build-app.ps1` ile derlenen imzalı paketi sunucuya yükleyip yayınlar. */
export function PublishUpdate({ server }: { server: UpdateInfo | undefined }) {
  const { ready, outbox, publish } = usePublisher();
  if (!ready) return null;
  const box = outbox.data;
  const v = box?.version ?? "";
  const same = !!server?.available && server.version === v && server.sha256 === box?.sha256;
  const older = !!server?.available && isOlder(v, server.version);
  return (
    <div className="mt-4 border-t border-line pt-3">
      <div className="text-sm font-semibold">{s.publishTitle}</div>
      <p className="mb-2 text-sm text-muted">{s.publishIntro}</p>
      {!box ? null : !box.available ? (
        <p className="text-sm text-muted">{box.reason_tr}</p>
      ) : publish.isSuccess ? (
        <p className="text-sm text-ok">{s.publishDone(v)}</p>
      ) : same ? (
        <p className="text-sm text-muted">{s.publishAlready(v)}</p>
      ) : older ? (
        <p className="text-sm text-muted">{s.publishOlder(v, server?.version ?? "")}</p>
      ) : (
        <div className="space-y-2">
          <p className="text-sm">{s.publishReady(v)}</p>
          {box.notes && <p className="whitespace-pre-line text-xs text-muted">{box.notes}</p>}
          <Button variant="primary" icon={<Upload className="size-4" />} busy={publish.isPending}
            onClick={() => publish.mutate()}>
            {s.publishSend}
          </Button>
          <SyncOverlay open={publish.isPending} title={tr.sync.publishTitle} hint={tr.sync.publishHint} />
        </div>
      )}
      <div className="mt-2"><ErrorNote error={outbox.error ?? publish.error} /></div>
    </div>
  );
}

/** Faz 83: bu bilgisayarda derlenen imzalı paketi herkese açık güncelleme sunucusuna gönderir; indiren herkese
 * düşer. Yalnız yerel çekirdek üzerinden (anahtar bu bilgisayarın DPAPI deposunda); her yayın onay ister ve yalnız
 * bu bilgisayara kurulup denenmiş sürüm gönderilir. */
export function PublishPublic() {
  const { bridge } = useCore();
  const local = useLocalCore();
  const qc = useQueryClient();
  const lep = local?.state === "ready" ? local.endpoint : null;
  const ready = !!lep && !!bridge?.updates.supported && PUBLIC_UPDATE_URL !== "";
  const [token, setToken] = useState("");
  const status = useQuery({
    queryKey: ["updates-public-status"],
    queryFn: ({ signal }) => apiAt<PublicUpdateStatus>(lep!, "/api/updates/public", { signal }),
    enabled: ready,
  });
  const outbox = useQuery({
    queryKey: ["updates-outbox"],
    queryFn: ({ signal }) => apiAt<UpdateOutbox>(lep!, "/api/updates/outbox", { signal }),
    enabled: ready,
  });
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["updates-public-status"] });
    void qc.invalidateQueries({ queryKey: ["updates"] });
  };
  const connect = useMutation({
    mutationFn: () => apiAt<PublicUpdateStatus>(lep!, "/api/updates/public", { method: "PUT", body: { url: PUBLIC_UPDATE_URL, token } }),
    onSuccess: () => {
      setToken("");
      refresh();
    },
  });
  const disconnect = useMutation({
    mutationFn: () => apiAt<PublicUpdateStatus>(lep!, "/api/updates/public", { method: "DELETE" }),
    onSuccess: refresh,
  });
  const publish = useMutation({
    mutationFn: () => apiAt<PublicUpdateStatus>(lep!, "/api/updates/public/publish", { method: "POST", body: { confirm: true } }),
    onSuccess: refresh,
  });
  if (!bridge?.updates.supported || !lep) return null;
  const st = status.data;
  const box = outbox.data;
  const v = box?.available ? (box.version ?? "") : "";
  const live = st?.live;
  const liveVersion = live?.ok && live.available ? (live.version ?? null) : null;
  const connected = !!st?.configured && !!st.usable && st.url === PUBLIC_UPDATE_URL;
  const same = !!liveVersion && liveVersion === v && live?.sha256 === box?.sha256;
  const older = !!liveVersion && !!v && isOlder(v, liveVersion);
  const tested = !!v && v === APP_VERSION;
  const body = () => {
    if (PUBLIC_UPDATE_URL === "") return <p className="text-sm text-muted">{s.publicNoUrl}</p>;
    if (st && !st.supported) return <p className="text-sm text-muted">{st.reason_tr}</p>;
    if (!connected) {
      return (
        <div className="space-y-2">
          <p className="text-sm text-muted">{s.publicConnectIntro(PUBLIC_UPDATE_URL)}</p>
          {!!st?.configured && st.url !== PUBLIC_UPDATE_URL && <p className="text-sm text-bad">{s.publicUrlChanged}</p>}
          <Field label={s.publicToken} hint={s.publicTokenHint}>
            <Input type="password" autoComplete="off" className="font-mono text-xs" value={token}
              onChange={(e) => setToken(e.target.value)} />
          </Field>
          <Button variant="primary" busy={connect.isPending} disabled={!token.trim()} onClick={() => connect.mutate()}>
            {s.publicConnect}
          </Button>
        </div>
      );
    }
    return (
      <div className="space-y-2">
        <p className="text-sm text-muted">
          {live?.ok ? (liveVersion ? s.publicLive(liveVersion) : s.publicLiveNone) : (live?.reason_tr ?? tr.common.dash)}
        </p>
        {!box ? null : !box.available ? (
          <p className="text-sm text-muted">{box.reason_tr}</p>
        ) : publish.isSuccess || same ? (
          <p className="text-sm text-ok">{s.publicDone(v)}</p>
        ) : older ? (
          <p className="text-sm text-muted">{s.publishOlder(v, liveVersion ?? "")}</p>
        ) : !tested ? (
          <p className="text-sm text-muted">{s.publicNotTested(v, APP_VERSION)}</p>
        ) : (
          <div className="space-y-2">
            <p className="text-sm">{s.publicReady(v)}</p>
            {box.notes && <p className="whitespace-pre-line text-xs text-muted">{box.notes}</p>}
            <Button variant="primary" icon={<Upload className="size-4" />} busy={publish.isPending}
              onClick={() => { if (window.confirm(s.publicConfirm(v))) publish.mutate(); }}>
              {s.publicSend}
            </Button>
            <SyncOverlay open={publish.isPending} title={tr.sync.publishTitle} hint={tr.sync.publishHint} />
          </div>
        )}
        <Button size="sm" variant="ghost" busy={disconnect.isPending} onClick={() => disconnect.mutate()}>
          {s.publicDisconnect}
        </Button>
      </div>
    );
  };
  return (
    <div className="mt-4 border-t border-line pt-3">
      <div className="text-sm font-semibold">{s.publicTitle}</div>
      <p className="mb-2 text-sm text-muted">{s.publicIntro}</p>
      {body()}
      <div className="mt-2"><ErrorNote error={status.error ?? outbox.error ?? connect.error ?? disconnect.error ?? publish.error} /></div>
    </div>
  );
}
