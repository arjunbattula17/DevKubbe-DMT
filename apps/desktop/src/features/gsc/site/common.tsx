// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Trafik > site ayrıntısı: "Sorgular", "Sayfalar" ve "Karşılaştırma" bölümlerinin paylaştığı parçalar
 * ("değişim nereden geldi" kartı, en çok tıklananlar tablosu, motorlara göre özet). */
import { type ReactNode, useState } from "react";
import { useTrafficChanges, useTrafficTop } from "@/api/hooks";
import type {
  TrafficChangeRow,
  TrafficChanges,
  TrafficCompare,
  TrafficDimension,
  TrafficEngine,
  TrafficEngineFilter,
  TrafficScope,
  TrafficSiteDetail,
} from "@/api/types";
import { LineChart } from "@/components/LineChart";
import { Badge, Button, Card, ErrorNote, Segmented, Table, Td } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { gun, ondalik, sayi, yuzde } from "@/lib/format";
import { Delta, ENGINE_COLOR, ENGINES, EngineDot, EngineLabel, ExternalText, isWebUrl, type Period, signed, Stack, t, urlPath } from "../shared";

export type Detail = Extract<TrafficSiteDetail, { empty: false }>;
type Metric = "clicks" | "impressions";

const span = (a: string, b: string) => (a === b ? gun(a) : `${gun(a)} – ${gun(b)}`);

/** Sorgu ya da sayfa: sayfa adresi sistem tarayıcısında açılır, yolu yazılır. */
export function KeyText({ value, url }: { value: string; url: boolean }) {
  return url && isWebUrl(value) ? (
    <ExternalText href={value} className="break-all">{urlPath(value)}</ExternalText>
  ) : (
    <span className="break-all" title={value}>{value}</span>
  );
}

export function EngineSplit({ engines }: { engines: Partial<Record<TrafficEngine, number>> }) {
  return (
    <div className="flex flex-wrap gap-x-2 text-xs">
      {ENGINES.flatMap((e) => {
        const v = engines[e];
        return v === undefined
          ? []
          : [
              <span key={e} className="tabular inline-flex items-center gap-1" title={t.top.engineClicks(t.engines[e], sayi(v))}>
                <EngineDot engine={e} />
                {sayi(v)}
              </span>,
            ];
      })}
    </div>
  );
}

export function EnginesSection({ d }: { d: Detail }) {
  const c = t.detail.engines.columns;
  const list = ENGINES.filter((e) => d.summary.engines[e]);
  return (
    <div className="grid gap-5 xl:grid-cols-2">
      <Card title={t.detail.engines.title}>
        <Table head={[c.engine, c.clicks, c.impressions, c.ctr, c.position, c.lastData]} numeric={[1, 2, 3, 4]}>
          {list.flatMap((e) => {
            const x = d.summary.engines[e];
            if (!x) return [];
            return [
              <tr key={e}>
                <Td><EngineLabel engine={e} /></Td>
                <Td><Stack main={sayi(x.current.clicks)} sub={<Delta now={x.current.clicks} prev={x.previous.clicks} />} /></Td>
                <Td><Stack main={sayi(x.current.impressions)} sub={<Delta now={x.current.impressions} prev={x.previous.impressions} />} /></Td>
                <Td className="tabular text-right">{yuzde(x.current.ctr)}</Td>
                <Td className="tabular text-right" title={e === "google" ? undefined : t.table.hints.positionOther}>{ondalik(x.current.position)}</Td>
                <Td className="whitespace-nowrap">{x.last_date ? gun(x.last_date) : tr.common.dash}</Td>
              </tr>,
            ];
          })}
        </Table>
        <p className="mt-2 text-xs text-muted">{t.detail.engines.note}</p>
      </Card>
      <Card title={t.detail.engines.chart}>
        <LineChart
          dates={d.daily.dates}
          height={180}
          shared
          series={list.flatMap((e) => {
            const s = d.daily.engines[e];
            return s ? [{ label: t.engines[e], color: ENGINE_COLOR[e], values: s.clicks }] : [];
          })}
        />
      </Card>
    </div>
  );
}

function changeNote(v: Extract<TrafficChanges, { empty: false }>, metric: Metric, multi: boolean): string {
  const c = t.changes;
  const m = v.metrics?.[metric];
  if (!m) return "";
  const siteDiff = v.site_total.current[metric] - v.site_total.previous[metric];
  const brDiff = m.breakdown_current - m.breakdown_previous;
  const parts = [c.note.totals(c.dims[v.dimension], signed(brDiff), signed(siteDiff))];
  if (multi && v.engines.length) parts.push(c.note.engines(v.engines.map((e) => t.engines[e]).join(", ")));
  for (const e of ENGINES) {
    const why = v.unsupported[e];
    if (why) parts.push(c.note.excluded(t.engines[e], why));
  }
  if (v.error) parts.push(c.note.failedPart(v.error));
  if (v.engines.includes("bing")) parts.push(c.note.bingWeekly);
  if (v.dimension === "query") parts.push(c.note.query);
  else if (Math.abs(brDiff - siteDiff) > Math.max(2, Math.abs(siteDiff) * 0.05)) parts.push(c.note.rounding);
  if (v.truncated) parts.push(c.note.truncated);
  parts.push(c.note.cache);
  return parts.join(" ");
}

function ChangeList({ title, rows, dim, metric }: { title: string; rows: TrafficChangeRow[]; dim: TrafficDimension; metric: Metric }) {
  const c = t.changes;
  return (
    <div className="min-w-0 space-y-2">
      <h4 className="text-sm font-medium">{title}</h4>
      {rows.length === 0 ? (
        <p className="text-sm text-muted">{c.none}</p>
      ) : (
        <Table head={[c.dims[dim], c.columns.before, c.columns.after, c.columns.diff]} numeric={[1, 2, 3]}>
          {rows.map((r) => {
            const now = r[metric];
            const before = metric === "clicks" ? r.prev_clicks : r.prev_impressions;
            const diff = now - before;
            return (
              <tr key={r.key}>
                <Td className="max-w-md">
                  <KeyText value={r.key} url={dim === "page"} />
                  {before === 0 ? <Badge tone="ok" className="ml-1.5">{c.new}</Badge> : now === 0 ? <Badge tone="bad" className="ml-1.5">{c.gone}</Badge> : null}
                </Td>
                <Td className="tabular text-right">{sayi(before)}</Td>
                <Td className="tabular text-right">{sayi(now)}</Td>
                <Td className={cn("tabular text-right font-semibold", diff > 0 ? "text-ok" : "text-bad")}>{signed(diff)}</Td>
              </tr>
            );
          })}
        </Table>
      )}
    </div>
  );
}

/** "Değişim nereden geldi?" kartı. `fixedDim` verilirse kırılım seçimi gizlenir (Sorgular/Sayfalar bölümleri);
 * `compare="yoy"` karşılaştırmayı geçen yılın aynı günlerine çevirir (Faz 88). */
export function ChangesCard({ projectId, days, engine, period, multi, fixedDim, compare = "prev" }: {
  projectId: number;
  days: number;
  engine: TrafficEngineFilter;
  period: Period;
  multi: boolean;
  fixedDim?: TrafficDimension;
  compare?: TrafficCompare;
}) {
  const c = t.changes;
  const [dimState, setDim] = useState<TrafficDimension>(fixedDim ?? "page");
  const dim = fixedDim ?? dimState;
  const [scope, setScope] = useState<TrafficScope>("day");
  const [metric, setMetric] = useState<Metric>("clicks");
  const q = useTrafficChanges(projectId, dim, scope, days, engine, compare);
  const v = q.data;

  let body: ReactNode;
  if (q.isLoading) body = <p className="text-sm text-muted">{c.loading(c.dims[dim])}</p>;
  else if (q.error) body = <ErrorNote error={q.error} />;
  else if (!v || v.empty) body = <p className="text-sm text-muted">{c.empty}</p>;
  else if (!v.metrics) {
    const reasons = ENGINES.flatMap((e) => (v.unsupported[e] ? [v.unsupported[e]] : [])).join(" ");
    const text = v.error ? c.failed(v.error) : [reasons || c.noData, dim === "page" && !v.engines.length ? c.note.noPageEngine : ""].filter(Boolean).join(" ");
    body = <p className={cn("text-sm", v.error ? "text-bad" : "text-muted")}>{text}</p>;
  } else {
    const m = v.metrics[metric];
    const before = v.site_total.previous[metric];
    const now = v.site_total.current[metric];
    const diff = now - before;
    const w = v.window;
    body = (
      <div className="space-y-4">
        <p className="flex flex-wrap items-baseline gap-x-3 gap-y-1 text-sm">
          <span className="text-muted">{c.flow(span(w.prev_start, w.prev_end), span(w.start, w.end))}</span>
          <span className="font-medium">{c.metrics[metric]}</span>
          <span className="tabular">{c.flow(sayi(before), sayi(now))}</span>
          <strong className={cn("tabular", diff > 0 ? "text-ok" : diff < 0 ? "text-bad" : "text-muted")}>{signed(diff)}</strong>
        </p>
        <div className="grid gap-5 xl:grid-cols-2">
          <ChangeList title={c.up} rows={m.up} dim={dim} metric={metric} />
          <ChangeList title={c.down} rows={m.down} dim={dim} metric={metric} />
        </div>
        <p className="text-xs text-muted">{changeNote(v, metric, multi)}</p>
      </div>
    );
  }

  return (
    <Card
      title={c.title}
      actions={
        <>
          {!fixedDim && <Segmented size="sm" label={c.dimension} value={dim} options={c.dims} onChange={setDim} />}
          <Segmented size="sm" label={c.scope} value={scope} options={{ day: c.lastDay, period: t.periods[period] }} onChange={setScope} />
          <Segmented size="sm" label={c.metric} value={metric} options={c.metrics} onChange={setMetric} />
        </>
      }
    >
      {body}
    </Card>
  );
}

const TOP_FIRST = 25;

export function TopCard({ projectId, dim, days, engine, multi, rowExtra }: {
  projectId: number;
  dim: TrafficDimension;
  days: number;
  engine: TrafficEngineFilter;
  multi: boolean;
  /** Satıra ek hücre (ör. tarama durumu rozeti; Sayfalar bölümünde kullanılır). */
  rowExtra?: (key: string) => ReactNode;
}) {
  const q = useTrafficTop(projectId, dim, days, engine);
  const [all, setAll] = useState(false);
  const c = t.top.columns;
  const v = q.data;
  const items = v && !v.empty ? v.items : [];
  const shown = all ? items : items.slice(0, TOP_FIRST);
  const notes =
    v && !v.empty
      ? [
          ...ENGINES.flatMap((e) => (v.unsupported[e] ? [t.changes.note.excluded(t.engines[e], v.unsupported[e])] : [])),
          ...(v.error ? [t.changes.note.failedPart(v.error)] : []),
        ]
      : [];
  return (
    <Card
      title={dim === "query" ? t.top.queries : t.top.pages}
      actions={
        items.length > TOP_FIRST && (
          <Button size="sm" variant="ghost" onClick={() => setAll(!all)}>{all ? t.top.showLess : t.top.showAll(items.length)}</Button>
        )
      }
    >
      {q.isLoading ? (
        <p className="text-sm text-muted">{t.top.loading}</p>
      ) : q.error ? (
        <ErrorNote error={q.error} />
      ) : items.length === 0 ? (
        <p className="text-sm text-muted">{t.top.empty}</p>
      ) : (
        <Table
          head={[dim === "query" ? c.query : c.page, c.clicks, ...(multi ? [c.engines] : []), c.impressions, c.ctr, c.position, ...(rowExtra ? [""] : [])]}
          numeric={multi ? [1, 3, 4, 5] : [1, 2, 3, 4]}
        >
          {shown.map((r) => (
            <tr key={r.key}>
              <Td className="max-w-md">
                <KeyText value={r.key} url={dim === "page"} />
              </Td>
              <Td><Stack main={sayi(r.clicks)} sub={<Delta now={r.clicks} prev={r.prev_clicks} />} /></Td>
              {multi && <Td><EngineSplit engines={r.engines} /></Td>}
              <Td className="tabular text-right">{sayi(r.impressions)}</Td>
              <Td className="tabular text-right">{yuzde(r.ctr)}</Td>
              <Td><Stack main={ondalik(r.position)} sub={<Delta now={r.position} prev={r.prev_position} mode="diff" inverse />} /></Td>
              {rowExtra && <Td>{rowExtra(r.key)}</Td>}
            </tr>
          ))}
        </Table>
      )}
      {notes.length > 0 && <p className="mt-2 text-xs text-muted">{notes.join(" ")}</p>}
    </Card>
  );
}
