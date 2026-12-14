// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Trafik > site ayrıntısı > Karşılaştırma > Geçen yıl (Faz 88): seçili dönem ile geçen yılın aynı haftaları
 * (364 gün önce). Geçen yıl verisi olmayan motor karşılaştırmaya girmez, sıfır sayılmaz (kural 6). */
import { useTrafficSite } from "@/api/hooks";
import type { TrafficEngine, TrafficEngineFilter } from "@/api/types";
import { LineChart } from "@/components/LineChart";
import { Card, ErrorNote, Spinner, Table, Td } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { gun, ondalik, sayi, yuzde } from "@/lib/format";
import { COLOR, Delta, ENGINES, type Period, t } from "../shared";
import { ChangesCard } from "./common";

const st = tr.traffic.site.compare.yoy;
const sum = (xs: number[]) => xs.reduce((a, b) => a + b, 0);

export function YoyCompare({ projectId, days, engine, period, multi }: {
  projectId: number;
  days: number;
  engine: TrafficEngineFilter;
  period: Period;
  multi: boolean;
}) {
  const q = useTrafficSite(projectId, days, engine, "yoy");
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorNote error={q.error} />;
  const d = q.data;
  if (!d || d.empty) return <p className="text-sm text-muted">{t.detail.empty}</p>;
  const coverage = d.coverage ?? {};
  const engines = ENGINES.filter((e) => coverage[e]);
  const usable: TrafficEngine[] = engines.filter((e) => (coverage[e]?.previous ?? 0) > 0);
  const notes = engines.flatMap((e) => {
    const c = coverage[e]!;
    if (c.previous === 0) return [st.missing(t.engines[e])];
    return c.previous < c.days ? [st.partial(t.engines[e], c.previous, c.days)] : [];
  });
  const w = d.window;
  const range = `${gun(w.start)} – ${gun(w.end)}`;
  const prevRange = `${gun(w.prev_start)} – ${gun(w.prev_end)}`;

  if (usable.length === 0) {
    return (
      <div className="space-y-5">
        <Card title={st.title}>
          <p className="text-sm text-muted">{st.noData}</p>
        </Card>
      </div>
    );
  }

  const pick = (e: TrafficEngine, side: "current" | "previous") => d.summary.engines[e]?.[side];
  const total = (side: "current" | "previous", f: "clicks" | "impressions") => sum(usable.map((e) => pick(e, side)?.[f] ?? 0));
  const clicks = [total("current", "clicks"), total("previous", "clicks")] as const;
  const imps = [total("current", "impressions"), total("previous", "impressions")] as const;
  const ctr = [imps[0] ? clicks[0] / imps[0] : null, imps[1] ? clicks[1] / imps[1] : null] as const;
  // Pozisyonu yalnız Google verir; Google karşılaştırılamıyorsa satır "—" kalır.
  const google = usable.includes("google");
  const pos = [google ? (pick("google", "current")?.position ?? null) : null, google ? (pick("google", "previous")?.position ?? null) : null] as const;
  const series = (key: "engines" | "prev_engines") =>
    d.daily.dates.map((_, i) => sum(usable.map((e) => d.daily[key]?.[e]?.clicks[i] ?? 0)));

  const rows = [
    { label: st.clicks, now: sayi(clicks[0]), then: sayi(clicks[1]), delta: <Delta now={clicks[0]} prev={clicks[1]} /> },
    { label: st.impressions, now: sayi(imps[0]), then: sayi(imps[1]), delta: <Delta now={imps[0]} prev={imps[1]} /> },
    { label: st.ctr, now: yuzde(ctr[0]), then: yuzde(ctr[1]), delta: <Delta now={ctr[0]} prev={ctr[1]} mode="points" /> },
    { label: st.position, now: ondalik(pos[0]), then: ondalik(pos[1]), delta: <Delta now={pos[0]} prev={pos[1]} mode="diff" inverse /> },
  ];
  const c = st.columns;
  return (
    <div className="space-y-5">
      <div className="grid gap-5 xl:grid-cols-2">
        <Card title={st.title}>
          <Table head={[c.metric, `${c.now} · ${range}`, `${c.then} · ${prevRange}`, c.change]} numeric={[1, 2, 3]}>
            {rows.map((r) => (
              <tr key={r.label}>
                <Td>{r.label}</Td>
                <Td className="tabular text-right">{r.now}</Td>
                <Td className="tabular text-right">{r.then}</Td>
                <Td className="text-right">{r.delta}</Td>
              </tr>
            ))}
          </Table>
          <p className="mt-2 text-xs text-muted">{[st.note, ...notes].join(" ")}</p>
        </Card>
        <Card title={st.chart}>
          <LineChart
            dates={d.daily.dates}
            height={180}
            shared
            series={[
              { label: st.thisPeriod, color: COLOR.clicks, values: series("engines") },
              { label: st.lastYear, color: COLOR.previous, values: series("prev_engines"), dashed: true },
            ]}
          />
        </Card>
      </div>
      <ChangesCard projectId={projectId} days={days} engine={engine} period={period} multi={multi} compare="yoy" />
    </div>
  );
}
