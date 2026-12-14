// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Trafik > site ayrıntısı > Fırsatlar (SiteTools.tsx'ten taşındı, Faz 33): tür süzgeci eklendi. */
import { useMemo, useState } from "react";
import { Link } from "react-router";
import { useGscComparison, useGscOpportunities, useGscTransitionOpportunity } from "@/api/hooks";
import type { GscOpportunityKind, GscOpportunityStatus } from "@/api/types";
import { severityTone } from "@/components/status";
import { Badge, Button, Card, EmptyState, ErrorNote, Select, Spinner, Table, Td } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { tarihSaat } from "@/lib/format";
import { trafficPath } from "../tabs";

const t = tr.searchConsole;
const st = tr.traffic.site.opportunities;

export function OpportunitiesSection({ projectId, days }: { projectId: number; days: number }) {
  const [status, setStatus] = useState<GscOpportunityStatus>("open");
  const [kind, setKind] = useState<GscOpportunityKind | "">("");
  const list = useGscOpportunities(projectId, status);
  const cmp = useGscComparison(projectId, days);
  const noData = cmp.data?.current.days_with_data === 0 && cmp.data.previous.days_with_data === 0;
  const mutate = useGscTransitionOpportunity();
  // Tür adı çekirdekten Türkçe gelir (kind_tr); süzgeçte ham kod (low_ctr…) gösterilmez.
  const kinds = useMemo(() => {
    const m = new Map<GscOpportunityKind, string>();
    for (const o of list.data ?? []) if (!m.has(o.kind)) m.set(o.kind, o.kind_tr || o.kind);
    return [...m.entries()];
  }, [list.data]);
  const rows = kind ? (list.data ?? []).filter((o) => o.kind === kind) : list.data;
  const pendingId = mutate.isPending ? mutate.variables?.id : undefined;
  return (
    <Card
      title={t.opportunities.title}
      actions={
        <>
          <Select className="w-auto" value={kind} onChange={(e) => setKind(e.target.value as GscOpportunityKind | "")} aria-label={st.kindFilter}>
            <option value="">{st.allKinds}</option>
            {kinds.map(([k, label]) => (
              <option key={k} value={k}>{label}</option>
            ))}
          </Select>
          <Select className="w-auto" value={status} onChange={(e) => setStatus(e.target.value as GscOpportunityStatus)} aria-label={st.statusFilter}>
            <option value="open">{t.opportunities.filters.open}</option>
            <option value="resolved">{t.opportunities.filters.resolved}</option>
            <option value="ignored">{t.opportunities.filters.ignored}</option>
          </Select>
        </>
      }
    >
      <p className="mb-2 text-xs text-muted">
        {st.growthNote}{" "}
        <Link className="text-accent underline" to={trafficPath("buyume")}>{st.growthLink}</Link>
      </p>
      <ErrorNote error={mutate.error} />
      {list.isLoading ? <Spinner /> : list.error ? (
        <ErrorNote error={list.error} />
      ) : !rows || rows.length === 0 ? (
        noData ? (
          <EmptyState title={t.comparison.noData} hint={t.opportunities.noData} />
        ) : (
          <EmptyState title={status === "open" ? t.opportunities.empty : t.opportunities.emptyFiltered} />
        )
      ) : (
        <Table head={[t.opportunities.columns.kind, t.opportunities.columns.title, t.opportunities.columns.severity, t.opportunities.columns.lastSeen, ""]}>
          {rows.map((o) => (
            <tr key={o.id}>
              <Td className="text-xs">{o.kind_tr}</Td>
              <Td>{o.title_tr}</Td>
              <Td>
                <Badge tone={severityTone(o.severity)}>{tr.labels.severity[o.severity] ?? o.severity}</Badge>
              </Td>
              <Td className="whitespace-nowrap text-xs text-muted">{tarihSaat(o.last_seen_at)}</Td>
              <Td>
                <div className="flex gap-1.5">
                  {o.status !== "resolved" && (
                    <Button size="sm" busy={pendingId === o.id && mutate.variables?.status === "resolved"} disabled={pendingId === o.id}
                      onClick={() => mutate.mutate({ id: o.id, status: "resolved" })}>
                      {t.opportunities.resolve}
                    </Button>
                  )}
                  {o.status === "open" && (
                    <Button size="sm" variant="ghost" busy={pendingId === o.id && mutate.variables?.status === "ignored"} disabled={pendingId === o.id}
                      onClick={() => mutate.mutate({ id: o.id, status: "ignored" })}>
                      {t.opportunities.ignore}
                    </Button>
                  )}
                  {o.status !== "open" && (
                    <Button size="sm" variant="ghost" busy={pendingId === o.id && mutate.variables?.status === "open"} disabled={pendingId === o.id}
                      onClick={() => mutate.mutate({ id: o.id, status: "open" })}>
                      {t.opportunities.reopen}
                    </Button>
                  )}
                </div>
              </Td>
            </tr>
          ))}
        </Table>
      )}
    </Card>
  );
}
