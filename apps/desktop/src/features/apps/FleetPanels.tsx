// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Uygulamalar ana sayfasının ortak panelleri: indirmeler (Android/iOS ayrı), dikkat isteyenler, indirme eğilimi, son durum
 * değişiklikleri ve yorumlar; kartlardaki mini eğilim çizgisi. Ölçülmeyen gün çizgide boşluktur, asla 0 sayılmaz (kural 6). */
import { useMemo, useState } from "react";
import { Link } from "react-router";
import type { AppStorePlatform, AppSummary, AppsOverview } from "@/api/types";
import { LineChart } from "@/components/LineChart";
import { Badge } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { LOCALE } from "@/i18n/lang";
import { degisim, once, sayi, tarih } from "@/lib/format";
import { both, installsOf, pairApps, PLATFORMS } from "./pairs";
import { PlatformBadge, sumText, TONE } from "./shared";

const s = tr.apps;
const h = tr.apps.hud;
const f = tr.apps.hud.fleetPanels;

const LINE: Record<AppStorePlatform, string> = { android: "var(--app-android)", ios: "var(--app-ios)" };

export const TREND_RANGES = [30, 90, 365] as const;
export type TrendRange = (typeof TREND_RANGES)[number];

/** Haftalık indirme değişimi; iki haftanın da her günü ölçülmediyse gösterilmez. */
export function WeekChange({ app }: { app: AppSummary }) {
  const c = app.installs_change;
  const d = c ? degisim(c.current, c.previous) : null;
  if (!c || !d) return null;
  return (
    <span className="app-delta" data-dir={d.yon} title={f.changeHint(sayi(c.current), sayi(c.previous), tarih(c.until))}>
      {d.metin}
    </span>
  );
}

/** Kartın altındaki 30 günlük indirme: mağaza başına bir çizgi, aynı ölçekte; tek başına ölçülen gün nokta olur. */
export function TrendLine({ apps }: { apps: AppSummary[] }) {
  const lines = apps.flatMap((a) => (a.installs_trend ? [{ a, values: a.installs_trend }] : []));
  if (lines.length === 0) return null;
  const max = Math.max(1, ...lines.flatMap((l) => l.values).filter((v): v is number => v !== null));
  const path = (values: (number | null)[]) =>
    values
      .map((v, i) => {
        if (v === null) return "";
        const at = `${((i / Math.max(1, values.length - 1)) * 100).toFixed(2)},${(22 - (v / max) * 20).toFixed(2)}`;
        return (values[i - 1] ?? null) === null ? `M${at}h0` : `L${at}`;
      })
      .join("");
  return (
    <div className="app-trend">
      <span>{f.trend30}</span>
      {lines.map(({ a }) => a.installs_change && (
        <span key={a.id} className="app-trend-change" data-platform={a.platform}>{s.platformShort[a.platform]}<WeekChange app={a} /></span>
      ))}
      <svg viewBox="0 0 100 24" preserveAspectRatio="none" aria-hidden>
        {lines.map(({ a, values }) => <path key={a.id} data-platform={a.platform} d={path(values)} vectorEffect="non-scaling-stroke" />)}
      </svg>
    </div>
  );
}

type ReasonTone = "bad" | "warn";
interface Reason {
  key: string;
  text: string;
  tab: string;
  tone: ReasonTone;
}

/** Uygulamanın ölçülmüş sorunları; her biri ayrıntıdaki ilgili sekmeye götürür. */
export function reasonsOf(app: AppSummary): Reason[] {
  const out: Reason[] = [];
  const add = (key: string, tone: ReasonTone, tab: string, text: string) => out.push({ key, tone, tab, text });
  const c = app.console;
  if (app.status?.tone === "bad") add("release", "bad", "releases", f.why.release(app.status.version));
  if (c?.tone === "bad") add("console", "bad", "overview", f.why.console);
  if (c?.active_issues) add("policy", c.worst === "error" ? "bad" : "warn", "overview", f.why.policy(c.active_issues));
  if (app.public?.published === false && app.account_id === null) add("missing", "bad", "overview", f.why.missing);
  if (app.vitals?.user_crash_rate?.over) add("crash", "bad", "vitals", f.why.crash);
  if (app.vitals?.user_anr_rate?.over) add("anr", "bad", "vitals", f.why.anr);
  if (app.reviews?.low_unanswered) add("reviews", "warn", "reviews", f.why.reviews(app.reviews.low_unanswered));
  if (app.sync && app.sync.failing.length > 0) add("sync", "warn", "sync", f.why.sync);
  return out;
}

const SHOWN = 6;
const to = (id: number, tab: string) => (tab === "overview" ? `/uygulamalar/${id}` : `/uygulamalar/${id}?sekme=${tab}`);

export function AttentionPanel({ apps }: { apps: AppSummary[] }) {
  const [open, setOpen] = useState(false);
  const rows = apps
    .map((app) => ({ app, reasons: reasonsOf(app) }))
    .filter((r) => r.reasons.length > 0)
    .sort((a, b) => Number(b.reasons.some((x) => x.tone === "bad")) - Number(a.reasons.some((x) => x.tone === "bad"))
      || b.reasons.length - a.reasons.length);
  if (rows.length === 0) return null;
  const bad = rows.some((r) => r.reasons.some((x) => x.tone === "bad"));
  return (
    <section className="hud-panel" aria-label={f.attention}>
      <h2 className="hud-h2" data-tone={bad ? "bad" : "warn"}><span>{f.attention}</span><small>{f.attentionSub(rows.length)}</small></h2>
      <ul className="app-att">
        {(open ? rows : rows.slice(0, SHOWN)).map(({ app, reasons }) => (
          <li key={app.id}>
            <PlatformBadge platform={app.platform} />
            <Link to={to(app.id, "overview")} className="app-att-name">{app.name}</Link>
            <span className="app-att-list">
              {reasons.map((r) => (
                <Link key={r.key} to={to(app.id, r.tab)} className="app-chip" data-tone={r.tone}>{r.text}</Link>
              ))}
            </span>
          </li>
        ))}
      </ul>
      {rows.length > SHOWN && (
        <button type="button" className="hud-btn mt-2" onClick={() => setOpen(!open)}>
          {open ? f.showLess : f.showAll(rows.length)}
        </button>
      )}
    </section>
  );
}

/** İki mağazanın payı: yeşil Android, mavi iOS; uzunluk en çok indirilene göre. */
function SplitBar({ values, max }: { values: Partial<Record<AppStorePlatform, number>>; max: number }) {
  return (
    <span className="app-dl-bar" aria-hidden>
      {PLATFORMS.map((p) => (values[p] ? <i key={p} data-platform={p} style={{ width: `${((values[p] ?? 0) / max) * 100}%` }} /> : null))}
    </span>
  );
}

const ROWS = 10;

/** Her uygulamanın indirmesi Android ve iOS sütunlarında yan yana; üstte bütün uygulamaların toplamı. */
export function InstallsPanel({ apps }: { apps: AppSummary[] }) {
  const [open, setOpen] = useState(false);
  const { cols, sums, rows, max } = useMemo(() => {
    const cols = PLATFORMS.filter((p) => apps.some((a) => a.platform === p));
    const rows = pairApps(apps)
      .map((pair) => {
        const totals = cols.flatMap((p) => pair.apps[p] ?? []).map((a) => a.installs_total?.total ?? null);
        return { ...pair, known: totals.reduce<number>((n, v) => n + (v ?? 0), 0), total: pair.unsure ? null : both(totals) };
      })
      .sort((x, y) => y.known - x.known || x.name.localeCompare(y.name, LOCALE));
    return { cols, rows, sums: cols.map((p) => ({ p, ...installsOf(apps, p) })), max: Math.max(1, ...rows.map((r) => r.known)) };
  }, [apps]);
  if (sums.every((x) => x.total === null)) return null;
  const two = cols.length > 1;
  const all = both(sums.map((x) => x.total));
  return (
    <section className="hud-panel" aria-label={f.installs}>
      <h2 className="hud-h2"><span>{f.installs}</span><small>{f.installsSub}</small></h2>
      <div className="overflow-x-auto">
        <table className="app-dl">
          <thead>
            <tr>
              <th scope="col">{s.columns.app}</th>
              {cols.map((p) => (
                <th key={p} scope="col"><PlatformBadge platform={p} /><small>{s.platforms[p]}</small></th>
              ))}
              {two && <th scope="col">{h.split.both}</th>}
            </tr>
          </thead>
          <tbody>
            <tr className="app-dl-sum">
              <th scope="row">{f.allApps}</th>
              {sums.map((x) => (
                <td key={x.p}>
                  <b data-off={x.total === null}>{x.total === null ? s.notMeasured : sayi(x.total)}</b>
                </td>
              ))}
              {two && (
                <td>
                  <b data-off={all === null} title={all === null ? f.partial : undefined}>{sayi(all)}</b>
                  {all !== null && all > 0 && <SplitBar max={all} values={Object.fromEntries(sums.map((x) => [x.p, x.total ?? 0]))} />}
                </td>
              )}
            </tr>
            {(open ? rows : rows.slice(0, ROWS)).map((r) => (
              <tr key={r.key}>
                <th scope="row">{r.name}</th>
                {cols.map((p) => {
                  const a = r.apps[p];
                  if (!a) return <td key={p}><span className="app-dl-off" title={r.unsure ? f.unsure : undefined}>{r.unsure ? tr.common.dash : f.notAdded}</span></td>;
                  return (
                    <td key={p}>
                      <Link to={to(a.id, "installs")} title={a.installs_total ? `${a.name} · ${s.since(tarih(a.installs_total.since))}` : a.name}>
                        <b data-off={!a.installs_total}>{a.installs_total ? sumText(a.installs_total) : s.notMeasured}</b>
                      </Link>
                    </td>
                  );
                })}
                {two && (
                  <td>
                    <b data-off={r.total === null} title={r.total !== null ? undefined : r.unsure ? f.unsure : f.partial}>{sayi(r.total)}</b>
                    <SplitBar max={max} values={{ android: r.apps.android?.installs_total?.total, ios: r.apps.ios?.installs_total?.total }} />
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length > ROWS && (
        <button type="button" className="hud-btn mt-2" onClick={() => setOpen(!open)}>{open ? f.showLess : f.showAll(rows.length)}</button>
      )}
    </section>
  );
}

export function TrendPanel({ data, days, onDays }: { data: AppsOverview; days: TrendRange; onDays: (d: TrendRange) => void }) {
  const shown = PLATFORMS.flatMap((p) => {
    const row = data.installs[p];
    return row ? [{ p, row }] : [];
  });
  const measured = shown.filter((x) => x.row.total !== null);
  return (
    <section className="hud-panel" aria-label={f.trend}>
      <h2 className="hud-h2"><span>{f.trend}</span><small>{f.trendSub}</small></h2>
      <div className="app-trend-top">
        {shown.map(({ p, row }) => (
          <div key={p} className="app-trend-sum" data-platform={p}>
            <span><PlatformBadge platform={p} />{f.inDays(data.dates.length)}</span>
            <b data-off={row.total === null}>{row.total === null ? tr.common.dash : sayi(row.total)}</b>
            <small>
              {row.until ? f.measuredUntil(row.apps_measured, row.apps, tarih(row.until)) : s.notMeasured}
            </small>
          </div>
        ))}
        <div className="app-seg ml-auto" role="group" aria-label={f.range}>
          {TREND_RANGES.map((d) => (
            <button key={d} type="button" className="hud-btn" aria-pressed={days === d} onClick={() => onDays(d)}>{f.days(d)}</button>
          ))}
        </div>
      </div>
      {measured.length > 0 ? (
        <LineChart
          dates={data.dates}
          height={150}
          shared
          series={measured.map(({ p, row }) => ({ label: s.platformShort[p] ?? p, color: LINE[p], values: row.values }))}
        />
      ) : (
        <p className="hud-empty">{f.trendEmpty}</p>
      )}
    </section>
  );
}

export function ActivityPanels({ data }: { data: AppsOverview }) {
  return (
    <div className="app-duo">
      <section className="hud-panel" aria-label={f.events}>
        <h2 className="hud-h2"><span>{f.events}</span><small>{f.eventsSub}</small></h2>
        {data.events.length === 0 ? (
          <p className="hud-empty">{s.detail.noEvents}</p>
        ) : (
          <ul className="app-feed">
            {data.events.map((e, i) => (
              <li key={`${e.listing_id}-${e.at}-${i}`}>
                <Link to={to(e.listing_id, "releases")}>
                  <span className="app-feed-top">
                    <PlatformBadge platform={e.platform} />
                    <b>{e.app_name}</b>
                    <time dateTime={e.at}>{once(e.at)}</time>
                  </span>
                  <span className="app-feed-body">
                    <Badge tone={TONE[e.to_tr.tone]}>{e.to_tr.state_tr}</Badge>
                    <small>{[s.detail.eventKind[e.kind], e.version, e.track_tr].filter(Boolean).join(" · ")}</small>
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>
      <section className="hud-panel" aria-label={f.reviews}>
        <h2 className="hud-h2"><span>{f.reviews}</span><small>{f.reviewsSub}</small></h2>
        {data.reviews.length === 0 ? (
          <p className="hud-empty">{f.reviewsEmpty}</p>
        ) : (
          <ul className="app-feed">
            {data.reviews.map((r) => (
              <li key={r.id}>
                <Link to={to(r.listing_id, "reviews")}>
                  <span className="app-feed-top">
                    <PlatformBadge platform={r.platform} />
                    <b>{r.app_name}</b>
                    <time dateTime={r.at}>{once(r.at)}</time>
                  </span>
                  <span className="app-feed-body">
                    <Badge tone={r.rating === null ? "neutral" : r.rating <= 2 ? "bad" : r.rating === 3 ? "warn" : "ok"}>
                      {r.rating === null ? tr.common.dash : s.stars(r.rating)}
                    </Badge>
                    {r.title && <strong>{r.title}</strong>}
                    <small>{r.answered ? f.answered : f.unanswered}</small>
                  </span>
                  {r.body && <span className="app-feed-text">{r.body}</span>}
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
