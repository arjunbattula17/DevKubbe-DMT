// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Trafik > site ayrıntısı > Sorunlu sayfalar (Faz 33): GSC trafiği alan sayfalar × tarama durumu kesişimi. */
import { useNavigate } from "react-router";
import { useTrafficIssues } from "@/api/hooks";
import type { TrafficEngineFilter, TrafficIssueSeverity } from "@/api/types";
import { Badge, Button, Card, ErrorNote, Spinner, Table, Td } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { sayi } from "@/lib/format";
import { KeyText } from "./common";

const st = tr.traffic.site.issues;
const TONE: Record<TrafficIssueSeverity, "critical" | "warn" | "info"> = { critical: "critical", warning: "warn", info: "info" };
const ORDER: TrafficIssueSeverity[] = ["critical", "warning", "info"];

export function IssuesSection({ projectId, days, engine }: { projectId: number; days: number; engine: TrafficEngineFilter }) {
  const navigate = useNavigate();
  const q = useTrafficIssues(projectId, days, engine);
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorNote error={q.error} />;
  const d = q.data;
  const c = st.columns;
  return (
    <Card title={st.title}>
      {engine !== "all" && engine !== "google" && <p className="mb-3 text-sm text-warn">{st.onlyGoogle}</p>}
      {!d || d.empty ? (
        <p className="text-sm text-muted">{st.empty}</p>
      ) : (
        <Table head={[c.page, c.reason, c.clicks, c.impressions, ""]} numeric={[2, 3]}>
          {[...d.rows].sort((a, b) => ORDER.indexOf(a.severity) - ORDER.indexOf(b.severity)).map((r) => (
            <tr key={r.page}>
              <Td className="max-w-md"><KeyText value={r.page} url /></Td>
              <Td>
                <Badge tone={TONE[r.severity]}>{st.severity[r.severity]}</Badge>{" "}
                <span className="text-xs text-muted">{st.reasons[r.reason] ?? r.reason}</span>
              </Td>
              <Td className="tabular text-right">{sayi(r.clicks)}</Td>
              <Td className="tabular text-right">{sayi(r.impressions)}</Td>
              <Td>
                {r.page_id !== null && (
                  <Button size="sm" variant="ghost" onClick={() => navigate(`/sayfalar/${r.page_id}`)}>{st.openPage}</Button>
                )}
              </Td>
            </tr>
          ))}
        </Table>
      )}
    </Card>
  );
}
