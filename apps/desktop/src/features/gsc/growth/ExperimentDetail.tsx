// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Faz 80: deney ayrıntısı — sayfa, uyarılar, Claude'un değişikliği (diff), ölçüm noktaları, olaylar, zaman çizelgesi. */
import { useGrowthExperiment } from "@/api/hooks";
import type { GrowthCheckpoint, GrowthTotals } from "@/api/types";
import { Badge, Button, Dialog, ErrorNote, Spinner, Table, Td } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { ondalik, sayi, tarih, tarihSaat } from "@/lib/format";
import { stateTone, verdictTone } from "./tones";

const d = tr.growth.detail;

const totals = (x: GrowthTotals) => `${sayi(x.clicks)} / ${sayi(x.impressions)}`;
const rel = (p: number | null) => (p === null ? tr.common.dash : `%${ondalik(p)}`);

function siteChange(m: GrowthCheckpoint): string {
  if (!m.site_before.clicks) return tr.common.dash;
  const after = (m.site_after.clicks * 28) / Math.max(1, m.day);
  return `%${ondalik(((after - m.site_before.clicks) / m.site_before.clicks) * 100)}`;
}

export function ExperimentDetail({ id, onClose }: { id: number; onClose: () => void }) {
  const q = useGrowthExperiment(id);
  const e = q.data;
  return (
    <Dialog open wide onClose={onClose} title={e ? d.title(e.post_slug) : ""} footer={<Button onClick={onClose}>{d.close}</Button>}>
      <ErrorNote error={q.error} />
      {!e ? (
        <Spinner />
      ) : (
        <div className="space-y-4 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={stateTone(e.state)}>{e.state_tr}</Badge>
            <Badge tone="info">{e.action_tr}</Badge>
            {e.verdict && <Badge tone={verdictTone(e.verdict)}>{e.verdict_label_tr}</Badge>}
          </div>
          <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs">
            <dt className="text-muted">{d.page}</dt>
            <dd className="break-all">{e.page_url}</dd>
            <dt className="text-muted">{d.file}</dt>
            <dd className="break-all">{e.source_file}</dd>
          </dl>
          {e.warning_tr && <p className="text-warn">{`${d.warning}: ${e.warning_tr}`}</p>}
          {e.verdict_tr && <p>{e.verdict_tr}</p>}
          {e.measure.length > 0 && (
            <section>
              <h3 className="mb-1 font-medium">{d.measure}</h3>
              <Table head={[d.measureHead.day, d.measureHead.before, d.measureHead.after, d.measureHead.site, d.measureHead.relative, d.measureHead.rank, d.measureHead.verdict]}>
                {e.measure.map((m) => (
                  <tr key={m.day}>
                    <Td>{sayi(m.day)}</Td>
                    <Td>{totals(m.page_before)}</Td>
                    <Td>{totals(m.page_after)}</Td>
                    <Td>{siteChange(m)}</Td>
                    <Td>{rel(m.relative_pct)}</Td>
                    <Td>{m.rank_before != null && m.rank_after != null ? d.rank(ondalik(m.rank_before), ondalik(m.rank_after)) : tr.common.dash}</Td>
                    <Td className="text-xs">{m.reason_tr || d.pending}</Td>
                  </tr>
                ))}
              </Table>
            </section>
          )}
          {e.confounders.length > 0 && (
            <section>
              <h3 className="mb-1 font-medium">{d.confounders}</h3>
              <ul className="list-disc pl-5 text-xs">
                {e.confounders.map((c) => (
                  <li key={`${c.kind}:${c.date}`}>{`${tarih(c.date)} — ${c.title_tr}`}</li>
                ))}
              </ul>
            </section>
          )}
          {e.recovery[0] && (
            <section>
              <h3 className="mb-1 font-medium">{d.recovery}</h3>
              <p className="text-xs">
                {e.recovery[0].recovered === true ? d.recovered.yes : e.recovery[0].recovered === false ? d.recovered.no : d.recovered.unknown}
              </p>
            </section>
          )}
          <section>
            <h3 className="mb-1 font-medium">{d.diff}</h3>
            {e.claude_run?.warnings && e.claude_run.warnings.length > 0 && (
              <p className="mb-1 text-xs text-warn">{`${d.runWarnings}: ${e.claude_run.warnings.join("; ")}`}</p>
            )}
            {e.claude_run?.diff_text ? (
              <pre className="max-h-72 overflow-auto rounded-md border border-line bg-panel-2 p-2 text-[11px] leading-snug">{e.claude_run.diff_text}</pre>
            ) : (
              <p className="text-xs text-muted">{d.noDiff}</p>
            )}
          </section>
          {e.events && e.events.length > 0 && (
            <section>
              <h3 className="mb-1 font-medium">{d.timeline}</h3>
              <ol className="space-y-0.5 text-xs">
                {e.events.map((ev, i) => (
                  <li key={i}>
                    <span className="text-muted">{`${tarihSaat(ev.at)} · ${ev.actor} — `}</span>
                    {ev.detail_tr ?? ev.event}
                  </li>
                ))}
              </ol>
            </section>
          )}
        </div>
      )}
    </Dialog>
  );
}
