// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Trafik > site ayrıntısı > Sayfalar > Aynı sorguda yarışan sayfalar (Faz 88, yalnız Google): aynı sorguda
 * gösterim alan birden çok sayfa ve gösterim payları. */
import { useState } from "react";
import { useTrafficCannibalization } from "@/api/hooks";
import { Badge, Button, Card, ErrorNote, Table, Td } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { ondalik, sayi, yuzde } from "@/lib/format";
import { KeyText } from "./common";

const st = tr.traffic.site.cannibal;
const FIRST = 20;
/** En güçlü sayfa gösterimlerin bundan azını alıyorsa trafik sayfalar arasında bölünmüş sayılır. */
const SPLIT_SHARE = 0.6;

export function CannibalCard({ projectId, days }: { projectId: number; days: number }) {
  const q = useTrafficCannibalization(projectId, days);
  const [all, setAll] = useState(false);
  const v = q.data;
  const items = v && !v.empty ? v.items : [];
  const shown = all ? items : items.slice(0, FIRST);
  const c = st.columns;
  return (
    <Card
      title={st.title}
      actions={
        items.length > FIRST && (
          <Button size="sm" variant="ghost" onClick={() => setAll(!all)}>{all ? st.showLess : st.showAll(items.length)}</Button>
        )
      }
    >
      {q.isLoading ? (
        <p className="text-sm text-muted">{st.loading}</p>
      ) : q.error ? (
        <ErrorNote error={q.error} />
      ) : !v || v.empty ? (
        <p className="text-sm text-muted">{v?.empty && v.reason === "no_google" ? st.noGoogle : st.empty}</p>
      ) : v.error ? (
        <p className="text-sm text-bad">{v.error}</p>
      ) : items.length === 0 ? (
        <p className="text-sm text-muted">{st.empty}</p>
      ) : (
        <div className="space-y-3">
          <p className="text-sm">{st.count(v.query_count)}</p>
          <Table head={[c.query, c.pages, c.clicks, c.impressions]} numeric={[2, 3]}>
            {shown.map((r) => (
              <tr key={r.query}>
                <Td className="max-w-xs align-top">
                  <span className="break-words">{r.query}</span>
                  {r.top_share < SPLIT_SHARE && <Badge tone="warn" className="ml-1.5" title={st.splitHint}>{st.split}</Badge>}
                </Td>
                <Td className="max-w-md">
                  <ul className="space-y-1">
                    {r.pages.map((p) => (
                      <li key={p.page} className="text-xs">
                        <KeyText value={p.page} url />
                        <span className="ml-1.5 tabular text-muted">{st.share(yuzde(p.share), ondalik(p.position))}</span>
                      </li>
                    ))}
                  </ul>
                </Td>
                <Td className="tabular text-right align-top">{sayi(r.clicks)}</Td>
                <Td className="tabular text-right align-top">{sayi(r.impressions)}</Td>
              </tr>
            ))}
          </Table>
          <p className="text-xs text-muted">{[st.note, ...(v.truncated ? [st.truncated] : [])].join(" ")}</p>
        </div>
      )}
    </Card>
  );
}
