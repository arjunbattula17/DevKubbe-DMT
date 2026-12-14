// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Trafik > site ayrıntısı > Olaylar / Deploy (Faz 33): commit'ler, sayfa değişiklikleri, bildirimler ve
 * her deploy için önceki/sonraki 7 günün tıklama-gösterim karşılaştırması. */
import { useTrafficTimeline } from "@/api/hooks";
import { severityTone } from "@/components/status";
import { Badge, Card, ErrorNote, Spinner, Table, Td } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { gun, sayi, tarihSaat } from "@/lib/format";
import { signed } from "../shared";

const st = tr.traffic.site.timeline;

export function TimelineSection({ projectId, days }: { projectId: number; days: number }) {
  const q = useTrafficTimeline(projectId, days);
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorNote error={q.error} />;
  const d = q.data;
  const empty = !d || (d.commits.length === 0 && Object.keys(d.page_change_counts).length === 0 && d.notifications.length === 0);
  if (!d || empty) return <p className="text-sm text-muted">{st.empty}</p>;
  const ic = st.impact.columns;
  const cc = st.commitColumns;
  return (
    <div className="space-y-5">
      <Card title={st.commits}>
        <Table head={[cc.date, cc.sha, cc.author, cc.subject]}>
          {d.commits.map((c) => (
            <tr key={c.sha}>
              <Td className="whitespace-nowrap text-xs text-muted">{tarihSaat(c.committed_at)}</Td>
              <Td className="font-mono text-xs">{c.sha.slice(0, 7)}</Td>
              <Td className="text-xs text-muted">{c.author}</Td>
              <Td>{c.subject}</Td>
            </tr>
          ))}
        </Table>
        {Object.keys(d.page_change_counts).length > 0 && (
          <ul className="mt-3 flex flex-wrap gap-2 text-xs text-muted">
            {Object.entries(d.page_change_counts)
              .sort(([a], [b]) => (a < b ? 1 : -1))
              .map(([day, n]) => (
                <li key={day}>{`${gun(day)}: ${st.pageChanges(n)}`}</li>
              ))}
          </ul>
        )}
      </Card>
      {d.notifications.length > 0 && (
        <Card title={st.notifications}>
          <ul className="space-y-1.5 text-sm">
            {d.notifications.map((n) => (
              <li key={n.id} className="flex items-baseline gap-2">
                <Badge tone={severityTone(n.severity)}>{tr.status.severity[n.severity] ?? n.severity}</Badge>
                <span className="text-xs text-muted">{tarihSaat(n.ts)}</span>
                <span>{n.title_tr}</span>
              </li>
            ))}
          </ul>
        </Card>
      )}
      {d.deploy_impact.length > 0 && (
        <Card title={st.impact.title}>
          <Table head={[ic.date, ic.before, ic.after, ic.diff]} numeric={[1, 2, 3]}>
            {d.deploy_impact.map((r) => (
              <tr key={r.sha}>
                <Td className="whitespace-nowrap">{gun(r.date)}</Td>
                <Td className="tabular text-right">{sayi(r.before.clicks)}</Td>
                <Td className="tabular text-right">{r.pending ? st.impact.pending : sayi(r.after?.clicks ?? 0)}</Td>
                <Td className="tabular text-right">{r.pending ? tr.common.dash : signed(r.after!.clicks - r.before.clicks)}</Td>
              </tr>
            ))}
          </Table>
          <p className="mt-2 text-xs text-muted">{st.impact.note}</p>
        </Card>
      )}
    </div>
  );
}
