// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Trafik > site ayrıntısı > Karşılaştırma (Faz 33): dönem, motorlar arası, başka siteyle ve portföy ortancasıyla
 * karşılaştırma — kullanıcının onayladığı dört karşılaştırma türünün hepsi tek bölümde, sekmeyle seçilir. */
import { useMemo, useState } from "react";
import { useTrafficOverview, useTrafficSite } from "@/api/hooks";
import type { TrafficEngineFilter, TrafficSiteDetail } from "@/api/types";
import { LineChart } from "@/components/LineChart";
import { Card, ErrorNote, Segmented, Select, Spinner, Table, Td } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { ondalik, sayi, yuzde } from "@/lib/format";
import { COLOR, type Period, t } from "../shared";
import { ChangesCard, EnginesSection } from "./common";
import { YoyCompare } from "./YoyCompare";

type Detail = Extract<TrafficSiteDetail, { empty: false }>;
type Kind = "period" | "yoy" | "engines" | "other" | "portfolio";
const st = tr.traffic.site.compare;

function median(values: number[]): number | null {
  if (values.length === 0) return null;
  const s = [...values].sort((a, b) => a - b);
  const mid = Math.floor(s.length / 2);
  return s.length % 2 ? s[mid]! : (s[mid - 1]! + s[mid]!) / 2;
}

function pctChange(now: number, prev: number): number | null {
  return prev === 0 ? null : (now - prev) / prev;
}

/** İşaretli yüzde değişim ("+%76,6"); sayfanın geri kalanındaki değişim biçimiyle aynı. */
function signedPct(ratio: number | null): string {
  if (ratio === null) return tr.common.dash;
  return `${ratio > 0 ? t.signed.plus : ratio < 0 ? t.signed.minus : t.signed.zero}${yuzde(Math.abs(ratio))}`;
}

function OtherSiteCompare({ projectId, d, days, engine }: { projectId: number; d: Detail; days: number; engine: TrafficEngineFilter }) {
  const overview = useTrafficOverview(days, engine);
  const sites = overview.data && !overview.data.empty ? overview.data.sites.filter((s) => s.project_id !== projectId) : [];
  const [otherId, setOtherId] = useState<number | null>(null);
  const other = useTrafficSite(otherId ?? 0, days, engine);
  const otherDetail = other.data && !other.data.empty ? other.data : null;
  return (
    <Card title={st.kinds.other}>
      <Select className="mb-4 w-auto" value={otherId ?? ""} onChange={(e) => setOtherId(e.target.value ? Number(e.target.value) : null)} aria-label={st.other.pick}>
        <option value="">{st.other.placeholder}</option>
        {sites.map((s) => (
          <option key={s.project_id} value={s.project_id}>{s.name}</option>
        ))}
      </Select>
      {!otherId ? null : other.isLoading ? (
        <Spinner />
      ) : other.error ? (
        <ErrorNote error={other.error} />
      ) : !otherDetail ? (
        <p className="text-sm text-muted">{t.detail.empty}</p>
      ) : (
        <div className="space-y-5">
          <Table head={[st.other.columns.metric, st.other.columns.this, st.other.columns.that]} numeric={[1, 2]}>
            <tr>
              <Td>{st.other.clicks}</Td>
              <Td className="tabular text-right">{sayi(d.summary.current.clicks)}</Td>
              <Td className="tabular text-right">{sayi(otherDetail.summary.current.clicks)}</Td>
            </tr>
            <tr>
              <Td>{st.other.impressions}</Td>
              <Td className="tabular text-right">{sayi(d.summary.current.impressions)}</Td>
              <Td className="tabular text-right">{sayi(otherDetail.summary.current.impressions)}</Td>
            </tr>
            <tr>
              <Td>{st.other.ctr}</Td>
              <Td className="tabular text-right">{yuzde(d.summary.current.ctr)}</Td>
              <Td className="tabular text-right">{yuzde(otherDetail.summary.current.ctr)}</Td>
            </tr>
            <tr>
              <Td>{st.other.position}</Td>
              <Td className="tabular text-right">{ondalik(d.summary.current.position)}</Td>
              <Td className="tabular text-right">{ondalik(otherDetail.summary.current.position)}</Td>
            </tr>
          </Table>
          <div>
            <h4 className="mb-2 text-sm font-medium">{st.other.chart}</h4>
            <LineChart
              dates={d.daily.dates}
              height={170}
              shared
              series={[
                { label: d.name, color: COLOR.clicks, values: d.daily.current.clicks },
                { label: otherDetail.name, color: COLOR.previous, values: otherDetail.daily.current.clicks },
              ]}
            />
          </div>
        </div>
      )}
    </Card>
  );
}

function PortfolioCompare({ projectId, days, engine }: { projectId: number; days: number; engine: TrafficEngineFilter }) {
  const overview = useTrafficOverview(days, engine);
  if (overview.isLoading) return <Spinner />;
  if (overview.error) return <ErrorNote error={overview.error} />;
  const data = overview.data;
  if (!data || data.empty) return <p className="text-sm text-muted">{t.detail.empty}</p>;
  const mine = data.sites.find((s) => s.project_id === projectId);
  if (!mine) return <p className="text-sm text-muted">{t.detail.empty}</p>;

  const clicksChange = data.sites.map((s) => pctChange(s.current.clicks, s.previous.clicks)).filter((v): v is number => v !== null);
  const impressionsChange = data.sites.map((s) => pctChange(s.current.impressions, s.previous.impressions)).filter((v): v is number => v !== null);
  const ctrs = data.sites.map((s) => s.current.ctr).filter((v): v is number => v !== null);
  const positions = data.sites.map((s) => s.current.position).filter((v): v is number => v !== null);

  const mineClicksChange = pctChange(mine.current.clicks, mine.previous.clicks);
  const ranked = [...data.sites]
    .filter((s) => s.current.position !== null)
    .sort((a, b) => (a.current.position ?? Infinity) - (b.current.position ?? Infinity));
  const rankIdx = ranked.findIndex((s) => s.project_id === projectId);

  const m = st.portfolio.metrics;
  const rows: { label: string; mine: string; medianText: string }[] = [
    { label: m.clicks, mine: signedPct(mineClicksChange), medianText: st.portfolio.median(signedPct(median(clicksChange))) },
    { label: m.impressions, mine: signedPct(pctChange(mine.current.impressions, mine.previous.impressions)), medianText: st.portfolio.median(signedPct(median(impressionsChange))) },
    { label: m.ctr, mine: yuzde(mine.current.ctr), medianText: st.portfolio.median(yuzde(median(ctrs))) },
    { label: m.position, mine: ondalik(mine.current.position), medianText: st.portfolio.median(ondalik(median(positions))) },
  ];

  return (
    <Card title={st.portfolio.title}>
      <div className="space-y-4">
        <p className="text-sm">{rankIdx >= 0 ? st.portfolio.rank(rankIdx + 1, ranked.length) : st.portfolio.noRank}</p>
        <Table head={[st.portfolio.columns.metric, st.portfolio.columns.mine, st.portfolio.columns.median]} numeric={[1]}>
          {rows.map((r) => (
            <tr key={r.label}>
              <Td>{r.label}</Td>
              <Td className="tabular text-right">{r.mine}</Td>
              <Td className="text-xs text-muted">{r.medianText}</Td>
            </tr>
          ))}
        </Table>
      </div>
    </Card>
  );
}

export function CompareSection({ projectId, d, days, engine, period, multi }: {
  projectId: number;
  d: Detail;
  days: number;
  engine: TrafficEngineFilter;
  period: Period;
  multi: boolean;
}) {
  const [kind, setKind] = useState<Kind>("period");
  const options = useMemo(
    () => ({
      period: st.kinds.period,
      yoy: st.kinds.yoy,
      engines: st.kinds.engines,
      other: st.kinds.other,
      portfolio: st.kinds.portfolio,
    }),
    [],
  );
  return (
    <div className="space-y-5">
      <Segmented value={kind} options={options} onChange={setKind} />
      {kind === "period" && <ChangesCard projectId={projectId} days={days} engine={engine} period={period} multi={multi} />}
      {kind === "yoy" && <YoyCompare projectId={projectId} days={days} engine={engine} period={period} multi={multi} />}
      {kind === "engines" && (multi ? <EnginesSection d={d} /> : <p className="text-sm text-muted">{t.detail.engines.note}</p>)}
      {kind === "other" && <OtherSiteCompare projectId={projectId} d={d} days={days} engine={engine} />}
      {kind === "portfolio" && <PortfolioCompare projectId={projectId} days={days} engine={engine} />}
    </div>
  );
}
