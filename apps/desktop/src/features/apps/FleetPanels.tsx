// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Uygulamalar ana sayfasının ortak panelleri: dikkat isteyenler, indirme eğilimi, son durum değişiklikleri ve yorumlar;
 * kartlardaki mini eğilim çizgisi. Ölçülmeyen gün çizgide boşluktur, asla 0 sayılmaz (kural 6). */
import { useState } from "react";
import { Link } from "react-router";
import type { AppStorePlatform, AppSummary, AppsOverview } from "@/api/types";
import { LineChart } from "@/components/LineChart";
import { Badge } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { degisim, once, sayi, tarih } from "@/lib/format";
import { PlatformBadge, TONE } from "./shared";

const s = tr.apps;
const f = tr.apps.hud.fleetPanels;

const PLATFORMS: AppStorePlatform[] = ["android", "ios"];
const LINE: Record<AppStorePlatform, string> = { android: "var(--hud-teal)", ios: "var(--hud-cyan)" };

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

/** Kartın altındaki 30 günlük indirme çizgisi; tek başına ölçülen gün nokta olur. */
export function TrendLine({ app }: { app: AppSummary }) {
  const values = app.installs_trend;
  if (!values) return null;
  const max = Math.max(1, ...values.filter((v): v is number => v !== null));
  const d = values
    .map((v, i) => {
      if (v === null) return "";
      const at = `${((i / Math.max(1, values.length - 1)) * 100).toFixed(2)},${(22 - (v / max) * 20).toFixed(2)}`;
      return (values[i - 1] ?? null) === null ? `M${at}h0` : `L${at}`;
    })
    .join("");
  return (
    <div className="app-trend">
      <span>{f.trend30}</span>
      <svg viewBox="0 0 100 24" preserveAspectRatio="none" aria-hidden>
        <path d={d} vectorEffect="non-scaling-stroke" />
      </svg>
      <WeekChange app={app} />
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
          <div key={p} className="app-trend-sum" style={{ borderColor: LINE[p] }}>
            <span>{s.platforms[p]}</span>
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
          series={measured.map(({ p, row }) => ({ label: s.platforms[p] ?? p, color: LINE[p], values: row.values }))}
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
