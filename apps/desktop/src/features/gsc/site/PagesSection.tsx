// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Trafik > site ayrıntısı > Sayfalar: en çok tıklanan sayfalar (her satırda tarama durumu rozeti varsa görünür),
 * Faz 88'den beri URL deseni bazlı sayfa grupları ve aynı sorguda yarışan sayfalar. */
import { useMemo } from "react";
import { useTrafficIssues } from "@/api/hooks";
import type { TrafficEngineFilter, TrafficIssueSeverity } from "@/api/types";
import { Badge } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { CannibalCard } from "./CannibalCard";
import { TopCard } from "./common";
import { PageGroupsCard } from "./PageGroupsCard";

const TONE: Record<TrafficIssueSeverity, "critical" | "warn" | "info"> = { critical: "critical", warning: "warn", info: "info" };

export function PagesSection({ projectId, days, engine, multi }: {
  projectId: number;
  days: number;
  engine: TrafficEngineFilter;
  multi: boolean;
}) {
  const issues = useTrafficIssues(projectId, days, engine);
  const byUrl = useMemo(() => {
    const m = new Map<string, { severity: TrafficIssueSeverity; reason: string }>();
    for (const r of issues.data?.rows ?? []) m.set(r.page, { severity: r.severity, reason: r.reason });
    return m;
  }, [issues.data]);
  const st = tr.traffic.site.issues;
  return (
    <div className="space-y-5">
      <TopCard
        projectId={projectId}
        dim="page"
        days={days}
        engine={engine}
        multi={multi}
        rowExtra={(key) => {
          const hit = byUrl.get(key);
          return hit ? <Badge tone={TONE[hit.severity]} title={st.reasons[hit.reason] ?? hit.reason}>{st.severity[hit.severity]}</Badge> : null;
        }}
      />
      <PageGroupsCard projectId={projectId} days={days} engine={engine} />
      <CannibalCard projectId={projectId} days={days} />
    </div>
  );
}
