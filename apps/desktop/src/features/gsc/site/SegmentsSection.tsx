// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Trafik > site ayrıntısı > Segmentler (Faz 33): cihaz/ülke/arama görünümü kırılımı. Yalnız Google verir. */
import { useTrafficSegments } from "@/api/hooks";
import type { TrafficDimRow, TrafficEngineFilter } from "@/api/types";
import { SegmentBar } from "@/components/SegmentBar";
import { Card, ErrorNote, Spinner, Table, Td } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { countryCodeTr } from "@/lib/countries";
import { ondalik, sayi, yuzde } from "@/lib/format";
import { COLOR, Delta } from "../shared";

const st = tr.traffic.site.segments;
const DEVICE_COLOR: Record<string, string> = { MOBILE: COLOR.clicks, DESKTOP: COLOR.position, TABLET: COLOR.ctr };

function DeviceTable({ rows }: { rows: TrafficDimRow[] }) {
  const c = st.device.columns;
  return (
    <Table head={[c.device, c.clicks, c.impressions, c.ctr, c.position]} numeric={[1, 2, 3, 4]}>
      {rows.map((r) => (
        <tr key={r.value}>
          <Td>{st.device.names[r.value] ?? r.value}</Td>
          <Td><span className="tabular">{sayi(r.clicks)}</span> <Delta now={r.clicks} prev={r.prev_clicks} /></Td>
          <Td><span className="tabular">{sayi(r.impressions)}</span> <Delta now={r.impressions} prev={r.prev_impressions} /></Td>
          <Td className="tabular text-right">{yuzde(r.ctr)}</Td>
          <Td className="tabular text-right">{ondalik(r.position)}</Td>
        </tr>
      ))}
    </Table>
  );
}

function CountryTable({ rows }: { rows: TrafficDimRow[] }) {
  const c = st.country.columns;
  return (
    <Table head={[c.country, c.clicks, c.impressions, c.ctr, c.position]} numeric={[1, 2, 3, 4]}>
      {rows.map((r) => (
        <tr key={r.value}>
          <Td>{countryCodeTr(r.value)}</Td>
          <Td className="tabular text-right">{sayi(r.clicks)}</Td>
          <Td className="tabular text-right">{sayi(r.impressions)}</Td>
          <Td className="tabular text-right">{yuzde(r.ctr)}</Td>
          <Td className="tabular text-right">{ondalik(r.position)}</Td>
        </tr>
      ))}
    </Table>
  );
}

function AppearanceTable({ rows }: { rows: TrafficDimRow[] }) {
  const c = st.appearance.columns;
  if (rows.length === 0) return <p className="text-sm text-muted">{st.appearance.empty}</p>;
  return (
    <Table head={[c.kind, c.clicks, c.impressions, c.ctr, c.position]} numeric={[1, 2, 3, 4]}>
      {rows.map((r) => (
        <tr key={r.value}>
          <Td>{r.value}</Td>
          <Td className="tabular text-right">{sayi(r.clicks)}</Td>
          <Td className="tabular text-right">{sayi(r.impressions)}</Td>
          <Td className="tabular text-right">{yuzde(r.ctr)}</Td>
          <Td className="tabular text-right">{ondalik(r.position)}</Td>
        </tr>
      ))}
    </Table>
  );
}

export function SegmentsSection({ projectId, days, engine }: { projectId: number; days: number; engine: TrafficEngineFilter }) {
  const q = useTrafficSegments(projectId, days, engine);
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorNote error={q.error} />;
  const d = q.data;
  if (!d || d.empty) return <p className="text-sm text-muted">{st.onlyGoogle}</p>;
  const coverageShort = d.coverage.days_with_data < d.coverage.days_requested;
  return (
    <div className="space-y-5">
      {engine !== "all" && engine !== "google" && <p className="text-sm text-warn">{st.onlyGoogle}</p>}
      {coverageShort && <p className="text-sm text-warn">{st.coverageWarning(d.coverage.days_with_data, d.coverage.days_requested)}</p>}
      <Card title={st.device.title}>
        <div className="space-y-3">
          <SegmentBar
            label={st.device.title}
            items={d.device.rows.map((r) => ({ key: r.value, label: st.device.names[r.value] ?? r.value, value: r.clicks, color: DEVICE_COLOR[r.value] ?? COLOR.previous }))}
          />
          <DeviceTable rows={d.device.rows} />
        </div>
      </Card>
      <Card title={st.country.title}>
        <CountryTable rows={d.country.rows} />
      </Card>
      <Card title={st.appearance.title}>
        <AppearanceTable rows={d.appearance.rows} />
      </Card>
    </div>
  );
}
