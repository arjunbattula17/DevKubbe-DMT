// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { useState } from "react";
import { Link } from "react-router";
import { useProjectGsc } from "@/api/hooks";
import { LineChart } from "@/components/LineChart";
import { Badge, Card, EmptyState, Select, Spinner, Table, Td } from "@/components/ui";
import { scopeHint } from "@/features/gsc/IndexScopes";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { adresYolu, degisim, gun, ondalik, sayi, tarihSaat, yuzde } from "@/lib/format";

const sc = tr.traffic.indexScope;

function Kpi({ label, now, prev, format, diff, invert }: {
  label: string;
  now?: number | null;
  prev?: number | null;
  format: (n: number | null | undefined) => string;
  /** Mutlak farkın yazımı (TO için yüzde puanı, pozisyon için ondalık). */
  diff?: (n: number) => string;
  invert?: boolean;
}) {
  const d = degisim(now, prev, diff);
  const good = d && (invert ? d.yon === "down" : d.yon === "up");
  const bad = d && (invert ? d.yon === "up" : d.yon === "down");
  return (
    <div className="rounded-lg border border-line p-3">
      <div className="text-xs text-muted">{label}</div>
      <div className="tabular mt-1 text-xl font-semibold">{format(now)}</div>
      <div className="mt-0.5 flex items-center gap-1.5 text-xs">
        {d && <span className={cn("font-medium", good && "text-ok", bad && "text-bad")}>{d.metin}</span>}
        <span className="text-muted">{`${tr.projectDetail.gsc.previous}: ${format(prev)}`}</span>
      </div>
    </div>
  );
}

export function GscLegacyPanel({ projectId }: { projectId: number }) {
  const [days, setDays] = useState(28);
  const q = useProjectGsc(projectId, days);
  const g = tr.projectDetail.gsc;
  if (q.isLoading) return <Spinner />;
  const data = q.data;
  if (!data?.available) return <Card><EmptyState title={g.unavailable} hint={data?.reason_tr}
      action={<Link to="/trafik" className="text-accent hover:underline">{g.openTraffic}</Link>} /></Card>;

  const series = data.series ?? [];
  const sitemapHasError = (data.sitemaps ?? []).some((s) => (s.errors ?? 0) > 0);

  return (
    <div className="space-y-4">
      <Card
        title={g.title}
        actions={
          <>
            {data.data_end && <span className="text-xs text-muted">{g.dataEnd(gun(data.data_end))}</span>}
            <Select className="w-28" value={days} onChange={(e) => setDays(Number(e.target.value))}>
              {[7, 28, 90, 180].map((d) => (
                <option key={d} value={d}>
                  {tr.common.days(d)}
                </option>
              ))}
            </Select>
          </>
        }
      >
        <p className="mb-3 text-xs text-muted">{g.source}</p>
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Kpi label={g.clicks} now={data.current?.clicks} prev={data.previous?.clicks} format={sayi} />
          <Kpi label={g.impressions} now={data.current?.impressions} prev={data.previous?.impressions} format={sayi} />
          <Kpi label={g.ctr} now={data.current?.ctr} prev={data.previous?.ctr} format={yuzde} diff={(n) => g.ctrPoints(ondalik(n * 100))} />
          <Kpi label={g.position} now={data.current?.position} prev={data.previous?.position} format={ondalik} diff={ondalik} invert />
        </div>
        <div className="mt-4">
          <LineChart
            dates={series.map((p) => p.date)}
            series={[
              { label: g.clicks, color: "var(--pcc-ok)", values: series.map((p) => p.clicks) },
              { label: g.impressions, color: "var(--pcc-info)", values: series.map((p) => p.impressions) },
            ]}
          />
        </div>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card
          title={g.verdicts}
          actions={
            // Faz 55: bu sayılar eski bir kopyadandır; kopya tarihi ve neden güncel sayıdan farklı olduğu yazar.
            <span className="flex items-center gap-2 text-xs text-muted" title={scopeHint("legacy")}>
              <Badge tone="warn">{sc.legacy.short}</Badge>
              {data.snapshot_at && <span>{sc.snapshotAt(tarihSaat(data.snapshot_at))}</span>}
            </span>
          }
        >
          <p className="mb-2 text-xs text-muted">{sc.legacy.hint}</p>
          <ul className="space-y-1.5">
            {(data.index_verdicts ?? []).map((v) => (
              <li key={v.verdict} className="flex items-center justify-between text-sm">
                <span title={v.verdict}>{g.verdictNames[v.verdict] ?? v.verdict}</span>
                <span className="tabular font-medium">{sayi(v.n)}</span>
              </li>
            ))}
          </ul>
        </Card>
        <Card title={g.sitemaps} actions={sitemapHasError && <Badge tone="bad">{g.hasErrors}</Badge>}>
          <Table head={[g.columns.url, g.columns.submitted, g.columns.errors, g.columns.warnings, g.columns.downloaded]}>
            {(data.sitemaps ?? []).map((s) => (
              <tr key={s.path}>
                <Td className="break-all font-mono text-xs" title={s.path}>{adresYolu(s.path)}</Td>
                <Td className="tabular">{sayi(s.submitted)}</Td>
                <Td className={cn("tabular", (s.errors ?? 0) > 0 && "font-semibold text-bad")}>{sayi(s.errors)}</Td>
                <Td className="tabular">{sayi(s.warnings)}</Td>
                <Td className="whitespace-nowrap text-xs text-muted">{tarihSaat(s.last_downloaded)}</Td>
              </tr>
            ))}
          </Table>
        </Card>
      </div>
    </div>
  );
}
