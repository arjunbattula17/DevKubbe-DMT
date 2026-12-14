// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Masaüstü widget'ı (Faz 17; içerik Faz 25; Faz 29'da gsc-panel widget'ının karşılığı; Faz 31'den beri ana pencereden
 * ayrı, ekranın sağ üstünde duran pencere — bkz. src-tauri widget.rs).
 * Performans ve Dizin sekmeleri Trafik sayfasının verisini gösterir (motor ve dönem seçimi o sayfayla ortak);
 * Bildirimler okunmamışları, Bugün açık kritik/yüksek bulguları listeler. Layout dışında bağımsız bir rota (bkz.
 * router.tsx "/widget"). Bir karta ya da bildirime tıklayınca ilgili sayfa ana pencerede açılır (sitenin Trafik
 * ayrıntısı, dizin bölümü, Veri gelişi…); widget yerinde kalır. Ayarlar PCC Ayarlar sayfasında kalır.
 */
import { PanelsTopLeft, Pin, RefreshCw, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { useCore } from "@/api/core";
import type { WidgetPlacement } from "@/bridge/shell";
import { useNotifications, useToday, useTrafficOverview, useTrafficRefresh } from "@/api/hooks";
import type { NotificationItem, TrafficEngineFilter } from "@/api/types";
import { SeverityBadge } from "@/components/status";
import { Badge, Button, EmptyState, ErrorNote, Segmented, Spinner, StatCard, Tabs } from "@/components/ui";
import { isAdmin, useAuth } from "@/features/auth/context";
import { FindingSeverityBadge } from "@/features/findings/shared";
import { ENGINES, t as traffic, useStoredJson, useTrafficFilters } from "@/features/gsc/shared";
import { TRAFFIC_EVENT_KINDS, trafficPath, type TrafficTab } from "@/features/gsc/tabs";
import { WidgetIndex, WidgetPerformance } from "@/features/gsc/WidgetTraffic";
import { tr } from "@/i18n/tr";
import { gun, kacGunOnce, once, saat, sayi, tarih } from "@/lib/format";
import { useWidgetDaySound } from "./useWidgetDaySound";

const w = tr.widget;
const TABS = ["performans", "dizin", "bildirimler", "bugun"] as const;
type WidgetTab = (typeof TABS)[number];
const isTab = (v: unknown): v is WidgetTab => typeof v === "string" && (TABS as readonly string[]).includes(v);

/** Üstteki "Trafik sayfasını aç" düğmesinin açtığı sekme. */
const PANEL_TAB: Record<WidgetTab, TrafficTab> = { performans: "performans", dizin: "dizin", bildirimler: "bildirimler", bugun: "performans" };

/** Dizinle ilgili bildirimler sitenin dizin bölümünü açar. */
const INDEX_KINDS = new Set(["gsc.index_added", "gsc.index_dropped", "indexing.batch_done", "indexing.engine_index_drop"]);

/** Bildirimin açtığı sayfa: Trafik bildirimi sitenin ayrıntısını (site yoksa Trafik › Bildirimler), diğerleri
 * Bildirimler sayfasını. */
function notificationPath(n: NotificationItem): string {
  if (!TRAFFIC_EVENT_KINDS.includes(n.kind)) return "/bildirimler";
  if (!n.project_id) return trafficPath("bildirimler");
  return trafficPath("performans", n.project_id, INDEX_KINDS.has(n.kind) ? "dizin" : "genel");
}

/** Verilen sayfayı ana pencerede açar; widget yerinde kalır (tarayıcıda yalnız yönlendirir). */
function useOpenFull() {
  const { bridge } = useCore();
  const navigate = useNavigate();
  return useCallback(
    (path: string) => {
      if (bridge?.widget.supported) void bridge.widget.openMain(path);
      else void navigate(path);
    },
    [bridge, navigate],
  );
}

/** "Her zaman üstte tut" (gsc-panel "sabitle"): üstte ↔ masaüstünde. Konum tepsi menüsünden değişirse düğme de değişir. */
function usePinned() {
  const { bridge } = useCore();
  const [placement, setPlacement] = useState<WidgetPlacement | null>(null);
  useEffect(() => {
    if (!bridge?.widget.supported) return;
    let live = true;
    void bridge.widget.placement().then((p) => {
      if (live) setPlacement(p);
    });
    const off = bridge.widget.onPlacement(setPlacement);
    return () => {
      live = false;
      off();
    };
  }, [bridge]);
  const toggle = useCallback(() => {
    if (!bridge?.widget.supported) return;
    const next: WidgetPlacement = placement === "ustte" ? "masaustu" : "ustte";
    setPlacement(next);
    void bridge.widget.setPlacement(next);
  }, [bridge, placement]);
  return { pinned: placement === "ustte", toggle };
}

function BildirimlerTab({ open }: { open: (path: string) => void }) {
  const b = w.bildirimler;
  const notes = useNotifications(true);
  if (notes.isLoading) return <Spinner />;
  if (notes.error) return <ErrorNote error={notes.error} />;
  const items = notes.data?.items ?? [];
  // Gün grupları (gsc-panel `gunGrubu`): Bugün, Dün, tarih.
  const groups = new Map<string, NotificationItem[]>();
  for (const n of items) {
    const ago = kacGunOnce(n.ts);
    const day = ago === 0 ? traffic.events.today : ago === 1 ? traffic.events.yesterday : tarih(n.ts);
    groups.set(day, [...(groups.get(day) ?? []), n]);
  }
  return (
    <div className="space-y-2">
      {items.length === 0 ? (
        <EmptyState title={b.empty} />
      ) : (
        [...groups].map(([day, list]) => (
          <section key={day}>
            <h3 className="text-caption font-medium text-muted">{day}</h3>
            <ul className="divide-y divide-line">
              {list.map((n) => (
                <li key={n.id}>
                  <button type="button" title={b.openHint} className="flex w-full items-start gap-2 py-2 text-left hover:bg-panel-2" onClick={() => open(notificationPath(n))}>
                    <SeverityBadge severity={n.severity} />
                    <span className="min-w-0 flex-1">
                      <span className="block text-xs font-medium">{n.title_tr}</span>
                      {n.body_tr && <span className="line-clamp-2 block text-caption text-muted">{n.body_tr}</span>}
                    </span>
                    <span className="tabular shrink-0 text-caption text-muted">{saat(n.ts)}</span>
                  </button>
                </li>
              ))}
            </ul>
          </section>
        ))
      )}
      <Button size="sm" variant="ghost" onClick={() => open("/bildirimler")}>{b.all}</Button>
    </div>
  );
}

function BugunTab({ open }: { open: (path: string) => void }) {
  const b = w.bugun;
  const q = useToday(5);
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorNote error={q.error} />;
  const data = q.data;
  if (!data) return null;
  const rulesRan = data.rules_ran === true;
  return (
    <div className="space-y-2">
      <div className="grid grid-cols-2 gap-2">
        <StatCard label={b.critical} value={rulesRan ? sayi(data.critical_count) : undefined} tone={data.critical_count > 0 ? "bad" : undefined} />
        <StatCard label={b.high} value={rulesRan ? sayi(data.high_count) : undefined} />
      </div>
      {!rulesRan ? (
        <p className="text-xs text-muted">{b.rulesNotReady}</p>
      ) : data.findings.length === 0 ? (
        <EmptyState title={b.empty} />
      ) : (
        <ul className="divide-y divide-line">
          {data.findings.map((f) => (
            <li key={f.id}>
              <button type="button" title={f.message_tr} className="flex w-full items-center gap-2 py-1.5 text-left text-xs hover:bg-panel-2" onClick={() => open("/bugun")}>
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-medium">{f.project_name}</span>
                  <span className="block truncate text-caption text-muted">{f.message_tr}</span>
                </span>
                <FindingSeverityBadge severity={f.severity} />
              </button>
            </li>
          ))}
        </ul>
      )}
      <Button size="sm" variant="ghost" onClick={() => open("/bugun")}>{b.open}</Button>
    </div>
  );
}

export function WidgetPage() {
  const { bridge } = useCore();
  const desktop = Boolean(bridge?.widget.supported);
  const open = useOpenFull();
  const { pinned, toggle: togglePinned } = usePinned();
  const [tab, setTab] = useStoredJson<WidgetTab>("pcc.widget.sekme", "performans", isTab);
  const { engine, setEngine, period, setPeriod, days } = useTrafficFilters();
  const overview = useTrafficOverview(days, engine);
  const data = overview.data;
  const available = data?.available_engines;
  const notes = useNotifications(true).data;
  const unread = notes?.unread ?? notes?.items.length ?? 0;
  const admin = isAdmin(useAuth());
  const refresh = useTrafficRefresh();
  const [queued, setQueued] = useState(false);

  // Seçili motor artık bağlı değilse "Tümü"ne dönülür (Trafik sayfasıyla aynı).
  useEffect(() => {
    if (available && engine !== "all" && !available.includes(engine)) setEngine("all");
  }, [available, engine, setEngine]);

  // "Sıraya alındı" notu kısa süre görünür; iş bitince sayılar olay akışıyla kendiliğinden yenilenir.
  useEffect(() => {
    if (!queued) return;
    const id = setTimeout(() => setQueued(false), 8000);
    return () => clearTimeout(id);
  }, [queued]);

  const engineOptions = Object.fromEntries(
    (["all", ...ENGINES] as TrafficEngineFilter[]).filter((e) => e === "all" || available?.includes(e)).map((e) => [e, traffic.engines[e]]),
  ) as Record<TrafficEngineFilter, string>;
  const trafficTab = tab === "performans" || tab === "dizin";
  const ready = data && !data.empty ? data : null;
  // Yeni günün verisi gelince başarı sesi (Faz 64).
  useWidgetDaySound(engine, ready?.window.end, overview.isPlaceholderData);

  return (
    <div className="hud-widget dark flex h-full flex-col bg-panel p-3">
      <div className="mb-2 flex items-start gap-1">
        <div className="min-w-0 flex-1">
          <div className="text-sm font-semibold">{w.title}</div>
          <div className="truncate text-xs text-muted">{ready ? w.subtitle(ready.sites.length, gun(ready.window.end)) : data ? traffic.info.waiting : ""}</div>
        </div>
        {admin && (
          <Button
            size="sm"
            variant="ghost"
            icon={<RefreshCw className="size-4" />}
            busy={refresh.isPending}
            title={traffic.actions.refreshHint}
            aria-label={traffic.actions.refresh}
            onClick={() => refresh.mutate(undefined, { onSuccess: () => setQueued(true) })}
          />
        )}
        {desktop && (
          <Button
            size="sm"
            variant="ghost"
            icon={<Pin className="size-4" />}
            className={pinned ? "bg-panel-2 text-ink" : undefined}
            title={w.pin}
            aria-label={w.pin}
            aria-pressed={pinned}
            onClick={togglePinned}
          />
        )}
        <Button size="sm" variant="ghost" icon={<PanelsTopLeft className="size-4" />} title={w.openPanel} aria-label={w.openPanel} onClick={() => open(trafficPath(PANEL_TAB[tab]))} />
        {desktop && (
          <Button size="sm" variant="ghost" icon={<X className="size-4" />} title={w.hideHint} aria-label={w.hide} onClick={() => void bridge?.widget.hide()} />
        )}
      </div>
      {trafficTab && Object.keys(engineOptions).length > 2 && (
        <div className="mb-2">
          <Segmented size="sm" label={traffic.engineFilter} value={engine} options={engineOptions} onChange={setEngine} />
        </div>
      )}
      <Tabs
        items={TABS.map((key) => ({ key, label: w.tabs[key], badge: key === "bildirimler" && unread > 0 ? <Badge tone="accent">{unread}</Badge> : undefined }))}
        value={tab}
        onChange={setTab}
      />
      <div className="min-h-0 flex-1 overflow-auto pt-2">
        {tab === "performans" &&
          (overview.isLoading ? (
            <Spinner />
          ) : overview.error ? (
            <ErrorNote error={overview.error} />
          ) : data ? (
            <WidgetPerformance data={data} period={period} onPeriod={setPeriod} open={open} />
          ) : null)}
        {tab === "dizin" && <WidgetIndex engine={engine} admin={admin} open={open} />}
        {tab === "bildirimler" && <BildirimlerTab open={open} />}
        {tab === "bugun" && <BugunTab open={open} />}
      </div>
      <ErrorNote error={refresh.error} />
      {trafficTab && (queued || ready) && (
        <button
          type="button"
          className="mt-2 truncate text-left text-caption text-muted hover:text-ink"
          title={w.footerHint}
          onClick={() => open(trafficPath("veri-gelisi"))}
        >
          {queued ? w.queued : ready ? w.footer(gun(ready.window.end), ready.last_sync_at ? once(ready.last_sync_at) : traffic.info.never) : null}
        </button>
      )}
    </div>
  );
}
