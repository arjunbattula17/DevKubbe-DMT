// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Trafik > site ayrıntısı > Sayfalar > Sayfa grupları (Faz 88): sayfa kırılımının URL desenine göre toplamı
 * (/blog/, /tur/…), önceki dönemle ya da geçen yılın aynı haftalarıyla. */
import { useState } from "react";
import { useTrafficGroups } from "@/api/hooks";
import type { TrafficCompare, TrafficEngineFilter, TrafficPageGroup } from "@/api/types";
import { Card, ErrorNote, Segmented, Table, Td } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { ondalik, sayi, yuzde } from "@/lib/format";
import { Delta, ENGINES, Stack, t } from "../shared";

const st = tr.traffic.site.groups;

function groupLabel(g: Pick<TrafficPageGroup, "kind" | "path">): string {
  if (g.kind === "home") return g.path === "/" ? st.home : `${st.home} (${g.path})`;
  if (g.kind === "root") return st.root(g.path);
  return g.path;
}

export function PageGroupsCard({ projectId, days, engine }: { projectId: number; days: number; engine: TrafficEngineFilter }) {
  const [compare, setCompare] = useState<TrafficCompare>("prev");
  const q = useTrafficGroups(projectId, days, engine, compare);
  const v = q.data;
  const c = st.columns;
  const notes =
    v && !v.empty
      ? [
          st.note(v.group_count, v.items.length),
          ...ENGINES.flatMap((e) => (v.unsupported[e] ? [t.changes.note.excluded(t.engines[e], v.unsupported[e])] : [])),
          ...(v.error ? [t.changes.note.failedPart(v.error)] : []),
          st.cache,
        ]
      : [];
  return (
    <Card
      title={st.title}
      actions={<Segmented size="sm" label={st.compare} value={compare} options={st.compareOptions} onChange={setCompare} />}
    >
      {q.isLoading ? (
        <p className="text-sm text-muted">{st.loading}</p>
      ) : q.error ? (
        <ErrorNote error={q.error} />
      ) : !v || v.empty || v.items.length === 0 ? (
        <p className="text-sm text-muted">{st.empty}</p>
      ) : (
        <Table head={[c.group, c.pages, c.clicks, c.before, c.impressions, c.ctr, c.position]} numeric={[1, 2, 3, 4, 5, 6]}>
          {v.items.map((g) => (
            <tr key={`${g.kind}:${g.path}`}>
              <Td className="max-w-md break-all">{groupLabel(g)}</Td>
              <Td className="tabular text-right">{sayi(g.pages)}</Td>
              <Td><Stack main={sayi(g.clicks)} sub={<Delta now={g.clicks} prev={g.prev_clicks} />} /></Td>
              <Td className="tabular text-right">{sayi(g.prev_clicks)}</Td>
              <Td><Stack main={sayi(g.impressions)} sub={<Delta now={g.impressions} prev={g.prev_impressions} />} /></Td>
              <Td className="tabular text-right">{yuzde(g.ctr)}</Td>
              <Td className="tabular text-right">{ondalik(g.position)}</Td>
            </tr>
          ))}
        </Table>
      )}
      {notes.length > 0 && <p className="mt-2 text-xs text-muted">{notes.join(" ")}</p>}
    </Card>
  );
}
