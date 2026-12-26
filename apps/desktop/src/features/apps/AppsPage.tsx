// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Uygulamalar (Faz 48; HUD görünümü Faz 66 dilinde): bütün projelerin Android/iOS uygulamaları tek panoda,
 * mağaza hesapları ayrı sekmede. Kartlar ölçülmüş duruma göre renklenir; ölçülmeyen değer "—"/"Ölçülmedi" (kural 6). */
import { Apple, ChevronRight, LayoutGrid, Plus, RefreshCw, Search, Smartphone } from "lucide-react";
import { type CSSProperties, type ReactNode, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router";
import { ApiError } from "@/api/client";
import { useAddApp, useAppsOverview, useAppStoreAccounts, useApps, useProjects, useReadPlayConsole, useRemoteApps } from "@/api/hooks";
import type { AppStorePlatform, AppSummary } from "@/api/types";
import { Badge, Button, Dialog, EmptyState, ErrorNote, Field, FieldGroup, Input, Segmented, Select, Spinner, Table, Td } from "@/components/ui";
import { HudBackdrop } from "@/components/HudBackdrop";
import { useCan } from "@/features/auth/context";
import { PageHelp } from "@/features/onboarding/PageHelp";
import { tr } from "@/i18n/tr";
import { once, sayi, tarih } from "@/lib/format";
import { foldTr } from "@/lib/fuzzy";
import { useTabParam } from "@/lib/useTabParam";
import { AccountsTab } from "./AccountsTab";
import { ActivityPanels, AttentionPanel, InstallsPanel, TrendLine, TrendPanel, type TrendRange, WeekChange } from "./FleetPanels";
import { both, installsOf, pairApps, PLATFORMS } from "./pairs";
import { AppStatus, CARD_TONES, type CardTone, cardTone, PlatformBadge, sumText, WeekSum } from "./shared";
import "./apps-hud.css";
import { LOCALE } from "@/i18n/lang";

const s = tr.apps;
const h = tr.apps.hud;
const TABS = ["apps", "accounts"] as const;
type PlatformFilter = "all" | AppStorePlatform;
type SortKey = keyof typeof h.sort;
type View = keyof typeof h.view;

/** "Önce dikkat isteyenler" sırası. */
const TONE_ORDER: Record<CardTone, number> = { bad: 0, wait: 1, none: 2, ok: 3 };

export interface AddPreset {
  platform: AppStorePlatform;
  accountId: number | null;
  storeId: string;
  label: string;
}

export function AddAppDialog({ open, onClose, preset }: { open: boolean; onClose: () => void; preset?: AddPreset | null }) {
  const can = useCan();
  const projects = useProjects();
  const accounts = useAppStoreAccounts(can.admin);
  const add = useAddApp();
  const [projectId, setProjectId] = useState<number | null>(null);
  const [platform, setPlatform] = useState<AppStorePlatform>(preset?.platform ?? "android");
  const [accountId, setAccountId] = useState<number | null>(preset?.accountId ?? null);
  const [storeId, setStoreId] = useState(preset?.storeId ?? "");
  const [label, setLabel] = useState(preset?.label ?? "");
  const remote = useRemoteApps(open ? accountId : null);
  const platformAccounts = (accounts.data ?? []).filter((a) => a.platform === platform);

  const reset = () => {
    setStoreId("");
    setLabel("");
    add.reset();
  };
  const submit = () => {
    if (projectId === null) return;
    add.mutate(
      { project_id: projectId, platform, store_id: storeId.trim(), label: label.trim() || undefined, account_id: accountId },
      { onSuccess: () => { reset(); onClose(); } },
    );
  };

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={s.addDialog.title}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>{tr.common.cancel}</Button>
          <Button variant="primary" busy={add.isPending} disabled={projectId === null || !storeId.trim()} onClick={submit}>
            {s.addDialog.submit}
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <Field label={s.addDialog.project}>
          <Select value={projectId ?? ""} onChange={(e) => setProjectId(e.target.value ? Number(e.target.value) : null)}>
            <option value="">{s.addDialog.pickProject}</option>
            {(projects.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
        </Field>
        {/* `<label>` değil grup: etikete tıklamak ilk düğmeyi (Android) tetikleyip seçilmiş hesabı/kimliği siliyordu. */}
        <FieldGroup label={s.addDialog.platform}>
          <Segmented
            label={s.addDialog.platform}
            value={platform}
            options={{ android: s.platforms.android, ios: s.platforms.ios }}
            onChange={(p) => {
              if (p === platform) return;
              setPlatform(p);
              setAccountId(null);
              setStoreId("");
            }}
          />
        </FieldGroup>
        {can.admin ? (
          <Field label={s.addDialog.account}>
            <Select value={accountId ?? ""} onChange={(e) => { setAccountId(e.target.value ? Number(e.target.value) : null); setStoreId(""); }}>
              <option value="">{s.addDialog.noAccountOption}</option>
              {platformAccounts.map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}
            </Select>
          </Field>
        ) : (
          <p className="text-xs text-muted">{s.addDialog.adminOnlyAccount}</p>
        )}
        {accountId !== null && (
          <Field label={s.addDialog.remoteApp}>
            {remote.isLoading ? <Spinner label={s.addDialog.remoteLoading} /> : remote.error ? <ErrorNote error={remote.error} /> : (
              <Select
                value={storeId}
                onChange={(e) => {
                  setStoreId(e.target.value);
                  const hit = remote.data?.find((r) => r.store_id === e.target.value);
                  if (hit?.name && !label) setLabel(hit.name);
                }}
              >
                <option value="">{s.addDialog.pickRemote}</option>
                {(remote.data ?? []).map((r) => (
                  <option key={r.store_id} value={r.store_id}>
                    {r.name ? `${r.name} (${r.store_id})` : r.store_id}
                    {r.project_name ? ` — ${s.addDialog.alreadyLinked(r.project_name)}` : ""}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        )}
        {accountId === null && (
          <Field label={s.addDialog.storeId} hint={s.addDialog.storeIdHint[platform]}>
            <Input value={storeId} onChange={(e) => setStoreId(e.target.value)} />
          </Field>
        )}
        <Field label={s.addDialog.label}>
          <Input value={label} onChange={(e) => setLabel(e.target.value)} />
        </Field>
        <ErrorNote error={add.error} />
      </div>
    </Dialog>
  );
}

/** Son eşitleme: hesapsızsa "Hesap bağlı değil", hata varsa kaç bölümde. */
function SyncText({ app }: { app: AppSummary }) {
  if (!app.sync) return <span title={s.noAccountHint}>{s.noAccount}</span>;
  return (
    <>
      <span>{app.sync.last_ok_at ? once(app.sync.last_ok_at) : s.neverSynced}</span>
      {app.sync.failing.length > 0 && <Badge tone="warn">{s.syncFailing(app.sync.failing.length)}</Badge>}
    </>
  );
}

const syncTone = (app: AppSummary) => (!app.sync ? "none" : app.sync.failing.length > 0 ? "bad" : app.sync.last_ok_at ? "ok" : "none");

function PlatformIcon({ platform }: { platform: AppStorePlatform }) {
  const Icon = platform === "ios" ? Apple : Smartphone;
  return <Icon aria-hidden />;
}

/** Kart hücresinde bir mağazanın değeri: renkli simge + sayı. */
function StoreValue({ app, children }: { app: AppSummary; children: ReactNode }) {
  return (
    <div className="app-val" data-platform={app.platform} title={s.platformShort[app.platform]}>
      <PlatformIcon platform={app.platform} />
      <span className="sr-only">{s.platformShort[app.platform]}</span>
      {children}
    </div>
  );
}

/** Bir uygulama = bir kart: Android ve iOS kaydının durumu, puanı, indirmesi, yorumu ve eşitlemesi aynı kartta. Mağaza
 *  satırı o kaydın ayrıntısına, başlık ilgilenilmesi en acil kayda götürür. */
function AppCard({ name, apps, index }: { name: string; apps: AppSummary[]; index: number }) {
  const main = [...apps].sort((x, y) => TONE_ORDER[cardTone(x)] - TONE_ORDER[cardTone(y)])[0];
  if (!main) return null;
  const tone = cardTone(main);
  return (
    <article className="app-card" data-tone={tone} style={{ "--i": index } as CSSProperties} aria-label={name}>
      {tone === "bad" && <span className="app-alert" aria-hidden />}
      <Link to={`/uygulamalar/${main.id}`} className="app-card-head" title={h.toneHint[tone]}>
        <span className="app-beacon" data-tone={tone}>
          <span className="app-icon">{apps.length > 1 ? <LayoutGrid aria-hidden /> : <PlatformIcon platform={main.platform} />}</span>
        </span>
        <span className="app-title">
          <span className="app-name">{name}</span>
          <span className="app-project">{main.project_name}</span>
        </span>
        <ChevronRight className="app-go" aria-hidden />
      </Link>
      <ul className="app-stores">
        {apps.map((a) => (
          <li key={a.id}>
            <Link to={`/uygulamalar/${a.id}`} className="app-store-row">
              <PlatformBadge platform={a.platform} />
              <span className="app-store-main">
                <AppStatus app={a} />
                <small>
                  {[a.name !== name && a.name, a.name !== a.store_id && a.store_id, a.public?.version && h.version(a.public.version),
                    a.public?.last_updated && h.updated(tarih(a.public.last_updated)), a.account_label].filter(Boolean).join(" · ")}
                </small>
              </span>
              <ChevronRight className="app-go" aria-hidden />
            </Link>
          </li>
        ))}
      </ul>
      <div className="app-cells">
        <div className="app-cell">
          <span>{h.cell.rating}</span>
          {apps.map((a) => {
            const rating = a.public?.rating ?? null;
            return (
              <StoreValue key={a.id} app={a}>
                <b data-off={rating === null}>{rating !== null ? rating.toFixed(1) : tr.common.dash}</b>
                {a.public?.rating_count != null && <small>{h.votes(sayi(a.public.rating_count))}</small>}
              </StoreValue>
            );
          })}
        </div>
        <div className="app-cell">
          <span>{h.cell.installs}</span>
          {apps.map((a) => (
            <StoreValue key={a.id} app={a}>
              <b data-off={!a.installs_total} title={a.installs_total ? s.since(tarih(a.installs_total.since)) : undefined}>{sumText(a.installs_total)}</b>
              <WeekSum v={a.installs_7d} />
            </StoreValue>
          ))}
        </div>
        <div className="app-cell">
          <span>{h.cell.reviews}</span>
          {apps.map((a) => (
            <StoreValue key={a.id} app={a}>
              <b data-off={!a.reviews}>{a.reviews ? sayi(a.reviews.new_7d) : tr.common.dash}</b>
              {a.reviews && a.reviews.low_7d > 0 && <small data-tone="warn">{h.lowShort(a.reviews.low_7d)}</small>}
            </StoreValue>
          ))}
        </div>
      </div>
      <TrendLine apps={apps} />
      <div className="app-foot">
        {apps.map((a) => (
          <span key={a.id} data-tone={syncTone(a)}>
            <i className="hud-dot" aria-hidden />
            {s.platformShort[a.platform]}
            <SyncText app={a} />
          </span>
        ))}
      </div>
    </article>
  );
}

function AppRow({ app }: { app: AppSummary }) {
  const navigate = useNavigate();
  const rating = app.public?.rating;
  return (
    <tr className="app-row" onClick={() => navigate(`/uygulamalar/${app.id}`)}>
      <Td>
        <div className="flex items-center gap-2">
          <PlatformBadge platform={app.platform} />
          <div className="min-w-0">
            <Link to={`/uygulamalar/${app.id}`} className="font-medium hover:underline" onClick={(e) => e.stopPropagation()}>
              {app.name}
            </Link>
            <div className="truncate font-mono text-xs text-muted">{app.store_id}</div>
          </div>
        </div>
      </Td>
      <Td>{app.project_name}</Td>
      <Td><AppStatus app={app} /></Td>
      <Td className="tabular">{rating != null ? s.rating(rating.toFixed(1), sayi(app.public?.rating_count ?? 0)) : tr.common.dash}</Td>
      <Td className="tabular text-right">
        <span title={app.installs_total ? s.since(tarih(app.installs_total.since)) : undefined}>{sumText(app.installs_total)}</span>
        <WeekSum v={app.installs_7d} className="block text-xs text-muted" />
        <WeekChange app={app} />
      </Td>
      <Td className="tabular text-right">
        {app.reviews ? <span className={app.reviews.low_7d > 0 ? "text-warn" : undefined}>{sayi(app.reviews.new_7d)}</span> : tr.common.dash}
      </Td>
      <Td><div className="flex flex-wrap items-center gap-1.5 text-xs"><SyncText app={app} /></div></Td>
      <Td><ChevronRight className="size-4 text-muted" /></Td>
    </tr>
  );
}

const R = 60;
const C = 2 * Math.PI * R;

/** Soldaki indirme özeti: Android, iOS ve ikisi birlikte; toplam ve son 7 gün. Eksik ölçüm altta açıkça yazar. */
function InstallSplit({ apps }: { apps: AppSummary[] }) {
  const d = h.split;
  const rows = PLATFORMS.map((p) => ({ p, ...installsOf(apps, p) })).filter((r) => r.apps > 0);
  const cell = (v: number | null) => <td><b data-off={v === null}>{v === null ? s.notMeasured : sayi(v)}</b></td>;
  const sum = (v: number | null) => <td><b data-off={v === null} title={v === null ? h.fleetPanels.partial : undefined}>{sayi(v)}</b></td>;
  const notes = rows.flatMap((r) => {
    const name = s.platformShort[r.p] ?? r.p;
    return [
      ...(r.measured > 0 && r.measured < r.apps ? [d.appsMeasured(name, r.measured, r.apps)] : []),
      ...(r.weekMeasured > 0 && r.weekMeasured < r.apps ? [d.weekMeasured(name, r.weekMeasured, r.apps)] : []),
      ...(r.days && r.days[0] < 7 ? [d.daysMeasured(name, r.days[0] === r.days[1] ? sayi(r.days[0]) : `${r.days[0]}-${r.days[1]}`)] : []),
    ];
  });
  return (
    <section className="hud-panel" aria-label={d.title}>
      <h2 className="hud-h2"><span>{d.title}</span><small>{h.weekSub}</small></h2>
      <table className="app-split">
        <thead>
          <tr><td /><th scope="col">{d.total}</th><th scope="col">{d.week}</th></tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.p}><th scope="row"><PlatformBadge platform={r.p} /></th>{cell(r.total)}{cell(r.week)}</tr>
          ))}
          {rows.length > 1 && rows.every((r) => r.total !== null || r.week !== null) && (
            <tr className="app-split-sum">
              <th scope="row">{d.both}</th>{sum(both(rows.map((r) => r.total)))}{sum(both(rows.map((r) => r.week)))}
            </tr>
          )}
        </tbody>
      </table>
      {notes.map((n) => <p key={n} className="app-split-note">{n}</p>)}
    </section>
  );
}

/** Filo halkası: dört kovanın payı; tıklanan kova süzgeç olur. */
function FleetRing({ counts, total, focus }: { counts: Record<CardTone, number>; total: number; focus: CardTone | null }) {
  const share = (t: CardTone) => (total ? (counts[t] / total) * C : 0);
  const segs = CARD_TONES.map((t, i) => {
    const len = share(t);
    const start = CARD_TONES.slice(0, i).reduce((a, x) => a + share(x), 0);
    return { t, i, len: len > 4 ? len - 2 : len, start };
  }).filter((x) => x.len > 0);
  return (
    <div className="app-ring" data-focus={focus ?? undefined}>
      <svg viewBox="0 0 156 156" aria-hidden>
        <circle className="app-ring-ticks" cx="78" cy="78" r="75" />
        <g transform="rotate(-90 78 78)">
          <circle className="app-ring-track" cx="78" cy="78" r={R} />
          {segs.map((x) => (
            <circle
              key={x.t}
              className="app-ring-seg"
              data-tone={x.t}
              data-on={focus === x.t}
              style={{ "--i": x.i } as CSSProperties}
              cx="78"
              cy="78"
              r={R}
              strokeDasharray={`${x.len} ${C - x.len}`}
              strokeDashoffset={-x.start}
            />
          ))}
        </g>
        <circle className="app-ring-inner" cx="78" cy="78" r="50" />
      </svg>
      <div className="app-ring-center">
        <b>{sayi(focus ? counts[focus] : total)}</b>
        <span>{focus ? h.tones[focus].toLocaleUpperCase(LOCALE) : h.ringCenter}</span>
      </div>
    </div>
  );
}

function AppsBoard({ onAdd }: { onAdd: () => void }) {
  const can = useCan();
  const apps = useApps();
  const [days, setDays] = useState<TrendRange>(30);
  const overview = useAppsOverview(days);
  // Eski sunucuda bu uç yoktur ("overview" uygulama kimliği sanılır): paneller sessizce gizlenir.
  const oldServer = overview.error instanceof ApiError && (overview.error.status === 404 || overview.error.status === 422);
  const [tone, setTone] = useState<CardTone | null>(null);
  const [platform, setPlatform] = useState<PlatformFilter>("all");
  const [project, setProject] = useState<number | null>(null);
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<SortKey>("attention");
  const [view, setView] = useState<View>("cards");

  const all = useMemo(() => apps.data ?? [], [apps.data]);
  const stats = useMemo(() => {
    const counts: Record<CardTone, number> = { bad: 0, wait: 0, ok: 0, none: 0 };
    const platforms: Record<AppStorePlatform, number> = { android: 0, ios: 0 };
    const projects = new Map<number, { name: string; n: number; bad: number }>();
    for (const a of all) {
      const t = cardTone(a);
      counts[t] += 1;
      platforms[a.platform] += 1;
      const p = projects.get(a.project_id) ?? { name: a.project_name, n: 0, bad: 0 };
      p.n += 1;
      if (t === "bad") p.bad += 1;
      projects.set(a.project_id, p);
    }
    const withReviews = all.filter((a) => a.reviews);
    return {
      counts,
      platforms,
      projects: [...projects.entries()].sort((x, y) => x[1].name.localeCompare(y[1].name, LOCALE)),
      withReviews: withReviews.length,
      newReviews: withReviews.reduce((n, a) => n + (a.reviews?.new_7d ?? 0), 0),
      lowReviews: withReviews.reduce((n, a) => n + (a.reviews?.low_7d ?? 0), 0),
    };
  }, [all]);

  const pairs = useMemo(() => pairApps(all), [all]);
  const { rows, cards } = useMemo(() => {
    const q = foldTr(query.trim());
    // Aynı uygulamanın Android ve iOS kaydı listede alt alta dursun diye ortak ad ve ortak (en acil) durumla sıralanır.
    const shared = new Map(pairs.flatMap((p) => {
      const own = Object.values(p.apps);
      const rank = Math.min(...own.map((a) => TONE_ORDER[cardTone(a)]));
      return own.map((a) => [a.id, { name: p.name, rank }] as const);
    }));
    const nameOf = (a: AppSummary) => shared.get(a.id)?.name ?? a.name;
    const rankOf = (a: AppSummary) => shared.get(a.id)?.rank ?? TONE_ORDER[cardTone(a)];
    const byName = (x: AppSummary, y: AppSummary) =>
      nameOf(x).localeCompare(nameOf(y), LOCALE) || x.project_id - y.project_id || x.platform.localeCompare(y.platform);
    const value: Record<"installs" | "week" | "rating", (a: AppSummary) => number | null> = {
      installs: (a) => a.installs_total?.total ?? null,
      week: (a) => a.installs_7d?.total ?? null,
      rating: (a) => a.public?.rating ?? null,
    };
    const cmp = (x: AppSummary, y: AppSummary) =>
      (sort === "name" ? 0 : sort === "attention" ? rankOf(x) - rankOf(y) : (value[sort](y) ?? -1) - (value[sort](x) ?? -1)) || byName(x, y);
    const rows = all
      .filter((a) =>
        (platform === "all" || a.platform === platform)
        && (tone === null || cardTone(a) === tone)
        && (project === null || a.project_id === project)
        && (!q || foldTr(`${a.name} ${a.store_id} ${a.project_name} ${s.platformShort[a.platform]} ${s.platforms[a.platform]}`).includes(q)))
      .sort(cmp);
    // Kart bir uygulamadır: bir kaydı süzgece uyuyorsa görünür, öbür mağazası da yazar (mağaza süzgeci hariç).
    const hit = new Set(rows.map((a) => a.id));
    const cards = pairs
      .map((p) => ({ key: p.key, name: p.name, apps: PLATFORMS.flatMap((x) => (platform === "all" || platform === x ? p.apps[x] ?? [] : [])) }))
      .filter((c) => c.apps.some((a) => hit.has(a.id)))
      .map((c) => {
        if (sort === "name" || sort === "attention") return { ...c, by: 0 };
        // İndirme iki mağazanın toplamı, puan yüksek olanı; hiç ölçülmeyen en sonda.
        const got = c.apps.flatMap((a) => value[sort](a) ?? []);
        return { ...c, by: got.length === 0 ? -1 : sort === "rating" ? Math.max(...got) : got.reduce((n, v) => n + v, 0) };
      })
      .sort((x, y) => (sort === "attention" ? rankOf(x.apps[0]!) - rankOf(y.apps[0]!) : y.by - x.by) || byName(x.apps[0]!, y.apps[0]!));
    return { rows, cards };
  }, [all, pairs, platform, tone, project, query, sort]);

  if (apps.isLoading) return <section className="hud-panel app-stack"><Spinner /></section>;
  if (apps.error) return <section className="hud-panel app-stack"><ErrorNote error={apps.error} /></section>;
  if (all.length === 0) {
    return (
      <section className="hud-panel app-stack">
        <EmptyState
          title={s.empty}
          hint={s.emptyHint}
          action={can.edit ? <Button variant="primary" icon={<Plus className="size-4" />} onClick={onAdd}>{s.add}</Button> : undefined}
        />
      </section>
    );
  }
  const filtered = tone !== null || platform !== "all" || project !== null || query.trim() !== "";
  const clear = () => { setTone(null); setPlatform("all"); setProject(null); setQuery(""); };

  return (
    <div className="hud-page-grid">
      <aside className="hud-page-side">
        <section className="hud-panel" aria-label={h.fleet}>
          <h2 className="hud-h2"><span>{h.fleet}</span><small>{h.fleetSub}</small></h2>
          <FleetRing counts={stats.counts} total={all.length} focus={tone} />
          <div className="hud-count-grid">
            {CARD_TONES.map((t, k) => (
              <button
                key={t}
                type="button"
                // Elektrik yalnız dikkat isteyen kovada (sorunlu, incelemede); sağlıklı/ölçülmemiş sakin kalır.
                className={t === "bad" || t === "wait" ? "hud-count hud-count-elektro" : "hud-count"}
                style={{ "--k": k } as CSSProperties}
                data-tone={t === "wait" ? "info" : t === "none" ? "dim" : t}
                data-zero={stats.counts[t] === 0}
                aria-pressed={tone === t}
                title={h.toneHint[t]}
                onClick={() => setTone(tone === t ? null : t)}
              >
                <b>{sayi(stats.counts[t])}</b>
                <span>{h.tones[t].toLocaleUpperCase(LOCALE)}</span>
              </button>
            ))}
          </div>
        </section>

        <InstallSplit apps={all} />

        <section className="hud-panel" aria-label={h.reviewsTitle}>
          <h2 className="hud-h2"><span>{h.reviewsTitle}</span><small>{h.week}</small></h2>
          <div className="app-tele">
            <div className="app-tele-row">
              <span>{h.reviews}</span>
              <b data-off={stats.withReviews === 0}>{stats.withReviews ? sayi(stats.newReviews) : tr.common.notMeasured}</b>
              {stats.withReviews > 0 && <small>{h.measuredOf(stats.withReviews, all.length)}</small>}
            </div>
            {stats.withReviews > 0 && (
              <div className="app-tele-row" data-tone={stats.lowReviews > 0 ? "warn" : undefined}>
                <span>{h.low}</span>
                <b>{sayi(stats.lowReviews)}</b>
              </div>
            )}
          </div>
        </section>

        <section className="hud-panel" aria-label={h.stores}>
          <h2 className="hud-h2"><span>{h.stores}</span><small>{h.storesSub(all.length)}</small></h2>
          <ul className="hud-proj">
            {(["all", "android", "ios"] as const).map((p) => (
              <li key={p}>
                <button type="button" aria-pressed={platform === p} onClick={() => setPlatform(p)}>
                  {p === "all" ? (
                    <span className="hud-mono text-[10.5px] tracking-widest">{h.allStores}</span>
                  ) : (
                    <span className="flex min-w-0 items-center gap-2"><PlatformBadge platform={p} />{s.platforms[p]}</span>
                  )}
                  <small>{sayi(p === "all" ? all.length : stats.platforms[p])}</small>
                </button>
              </li>
            ))}
          </ul>
        </section>

        {stats.projects.length > 1 && (
          <section className="hud-panel" aria-label={h.projects}>
            <h2 className="hud-h2"><span>{h.projects}</span><small>{sayi(stats.projects.length)}</small></h2>
            <ul className="hud-proj">
              <li>
                <button type="button" aria-pressed={project === null} onClick={() => setProject(null)}>
                  <span className="hud-mono text-[10.5px] tracking-widest">{h.allProjects}</span>
                  <small>{sayi(all.length)}</small>
                </button>
              </li>
              {stats.projects.map(([id, p]) => (
                <li key={id}>
                  <button type="button" aria-pressed={project === id} onClick={() => setProject(project === id ? null : id)}>
                    <span className="truncate">{p.name}</span>
                    <small data-tone={p.bad ? "bad" : undefined}>{sayi(p.n)}</small>
                  </button>
                </li>
              ))}
            </ul>
          </section>
        )}
      </aside>

      <div className="hud-page-body">
        <AttentionPanel apps={all} />
        <section className="hud-panel" aria-label={h.board}>
          <h2 className="hud-h2"><span>{h.board}</span><small>{view === "cards" ? h.boardSub(cards.length, pairs.length) : h.boardSub(rows.length, all.length)}</small></h2>
          <div className="app-tools">
            <label className="app-search">
              <Search aria-hidden />
              <Input type="search" placeholder={s.search} aria-label={s.search} value={query} onChange={(e) => setQuery(e.target.value)} />
            </label>
            <Select aria-label={h.sortLabel} value={sort} onChange={(e) => setSort(e.target.value as SortKey)}>
              {(Object.keys(h.sort) as SortKey[]).map((k) => <option key={k} value={k}>{h.sort[k]}</option>)}
            </Select>
            <div className="app-seg" role="group" aria-label={h.viewLabel}>
              {(Object.keys(h.view) as View[]).map((k) => (
                <button key={k} type="button" className="hud-btn" aria-pressed={view === k} onClick={() => setView(k)}>{h.view[k]}</button>
              ))}
            </div>
            {filtered && <button type="button" className="hud-btn" onClick={clear}>{h.clear}</button>}
          </div>
        </section>

        {rows.length === 0 ? (
          <section className="hud-panel"><p className="hud-empty">{h.noMatch}</p></section>
        ) : view === "cards" ? (
          // Süzgeç değişince kartlar yeniden sırayla belirsin (anahtar).
          <div key={`${tone}:${platform}:${project}:${sort}`} className="app-grid">
            {cards.map((c, i) => <AppCard key={c.key} name={c.name} apps={c.apps} index={i} />)}
          </div>
        ) : (
          <section className="hud-panel">
            <Table
              head={[s.columns.app, s.columns.project, s.columns.status, s.columns.rating, s.columns.installs, s.columns.reviews, s.columns.sync, ""]}
              numeric={[4, 5]}
            >
              {rows.map((a) => <AppRow key={a.id} app={a} />)}
            </Table>
          </section>
        )}
        <InstallsPanel apps={all} />
        {overview.data && <TrendPanel data={overview.data} days={days} onDays={setDays} />}
        {overview.error && !oldServer && <section className="hud-panel"><ErrorNote error={overview.error} /></section>}
        {overview.data && <ActivityPanels data={overview.data} />}
      </div>
    </div>
  );
}

/** Üst bant hapları: yalnız yüklenmiş veriden. */
function TopPills() {
  const apps = useApps();
  if (!apps.data || apps.data.length === 0) return null;
  const all = apps.data;
  const wait = all.filter((a) => cardTone(a) === "wait").length;
  const bad = all.filter((a) => cardTone(a) === "bad").length;
  const sync = all.filter((a) => (a.sync?.failing.length ?? 0) > 0).length;
  return (
    <div className="hud-status">
      <span className="hud-pill hud-mono">{h.pillTotal(pairApps(all).length)}</span>
      <span className="hud-pill hud-mono" data-tone={wait ? "warn" : undefined}><i aria-hidden className="hud-dot" />{h.pillWait(wait)}</span>
      <span className="hud-pill hud-mono" data-tone={bad ? "bad" : "ok"}><i aria-hidden className="hud-dot" />{h.pillBad(bad)}</span>
      {sync > 0 && <span className="hud-pill hud-mono" data-tone="warn"><i aria-hidden className="hud-dot" />{h.pillSync(sync)}</span>}
    </div>
  );
}

export function AppsPage() {
  const can = useCan();
  const [tab, setTab] = useTabParam(TABS, "apps");
  const [adding, setAdding] = useState(false);
  const [preset, setPreset] = useState<AddPreset | null>(null);
  const readConsole = useReadPlayConsole();
  const openAdd = (p: AddPreset | null = null) => {
    setPreset(p);
    setAdding(true);
  };
  return (
    <div className="hud-page dark hud-apps">
      <div className="hud-fx-scan" aria-hidden />
      <HudBackdrop />
      <h1 className="sr-only">{s.title}</h1>
      <header className="hud-panel hud-page-top">
        <div className="hud-brand" title={s.subtitle}>
          <span className="hud-glyph" aria-hidden>{tr.hud.glyph}</span>
          <span>{h.brand}</span>
          <em>{h.brandSub}</em>
        </div>
        <PageHelp extra={s.subtitle} />
        <TopPills />
        <div className="hud-page-actions">
          <div className="app-seg" role="group" aria-label={h.tabs}>
            {TABS.map((k) => (
              <button key={k} type="button" className="hud-btn" aria-pressed={tab === k} onClick={() => setTab(k)}>
                {s.tabs[k]}
              </button>
            ))}
          </div>
          {/* Faz 48b: Play Console'u (Chrome, salt-okunur) şimdi oku — ortak Chrome profili, yalnız yönetici */}
          {can.admin && (
            <Button size="sm" icon={<RefreshCw className="size-3.5" />} busy={readConsole.isPending} onClick={() => readConsole.mutate(null)}>
              {s.console.readAll}
            </Button>
          )}
          {can.edit && <Button size="sm" variant="primary" icon={<Plus className="size-3.5" />} onClick={() => openAdd()}>{s.add}</Button>}
        </div>
      </header>
      {readConsole.isSuccess && <p className="app-msg">{s.console.queued}</p>}
      {readConsole.error && <div className="mt-2"><ErrorNote error={readConsole.error} /></div>}
      {tab === "apps" ? (
        <AppsBoard onAdd={() => openAdd()} />
      ) : (
        <section className="hud-panel app-stack" aria-label={h.accounts}>
          <h2 className="hud-h2"><span>{h.accounts}</span><small>{h.accountsSub}</small></h2>
          <AccountsTab onAddApp={openAdd} />
        </section>
      )}
      {/* Her açılışta yeni form: önceki seçim ve hazır değerler (preset) temiz başlasın. */}
      {adding && <AddAppDialog open={adding} onClose={() => setAdding(false)} preset={preset} />}
    </div>
  );
}
