// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Performans: temsilci sayfalar için LCP/INP/CLS/boyut geçmişi. Gerçek PSI/CrUX çağrısı bu sürümde
 * kapalıdır (REAL_PSI_ENABLED=False); ölçüm yapılmadıysa "ölçülmedi" gösterilir, asla sahte değer değil. */
import { useState } from "react";
import { useEngineOff, useMeasurePerformance, usePageTypeName, usePerformanceHistory, usePerformanceSummary } from "@/api/hooks";
import { Badge, Button, Card, EmptyState, ErrorNote, OffNote, Spinner, Table, Td } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { adresYolu, bayt, ondalik, sayi, tarihSaat } from "@/lib/format";

const s = tr.performance;

function msCell(v: number | null): string {
  return v === null || v === undefined ? tr.common.dash : `${sayi(Math.round(v))} ms`;
}

function HistoryDialog({ projectId, url, onClose }: { projectId: number; url: string; onClose: () => void }) {
  const history = usePerformanceHistory(projectId, url);
  return (
    <Card title={`${s.historyTitle} — ${url}`} actions={<Button size="sm" variant="ghost" onClick={onClose}>{tr.common.close}</Button>}>
      {history.isLoading ? <Spinner /> : history.error ? <ErrorNote error={history.error} /> : !history.data?.items.length ? (
        <EmptyState title={s.historyEmpty} />
      ) : (
        <Table head={[s.columns.measuredAt, s.columns.lcp, s.columns.inp, s.columns.cls, s.columns.pageBytes, s.columns.imageBytes]}>
          {history.data.items.map((m) => (
            <tr key={m.id}>
              <Td className="whitespace-nowrap text-xs">{tarihSaat(m.measured_at)} · {m.device}</Td>
              <Td className="tabular text-xs">{msCell(m.lcp_ms)}</Td>
              <Td className="tabular text-xs">{msCell(m.inp_ms)}</Td>
              <Td className="tabular text-xs">{m.cls === null ? tr.common.dash : ondalik(m.cls)}</Td>
              <Td className="tabular text-xs">{bayt(m.page_bytes)}</Td>
              <Td className="tabular text-xs">{bayt(m.image_bytes)}</Td>
            </tr>
          ))}
        </Table>
      )}
    </Card>
  );
}

export function PerformanceTab({ projectId }: { projectId: number }) {
  const summary = usePerformanceSummary(projectId);
  const pageTypeName = usePageTypeName();
  const measure = useMeasurePerformance(projectId);
  const engineOff = useEngineOff("pagespeed");
  const [history, setHistory] = useState<string | null>(null);
  return (
    <div className="space-y-4">
      <Card
        title={s.title}
        actions={
          <Button size="sm" busy={measure.isPending} disabled={engineOff} title={engineOff ? s.disabledNote : undefined}
                  onClick={() => measure.mutate(undefined)}>
            {s.measureNow}
          </Button>
        }
      >
        <p className="mb-3 text-sm text-muted">{s.intro}</p>
        {engineOff && <OffNote className="mb-3">{s.disabledNote}</OffNote>}
        {measure.isSuccess && <p className="mb-3 text-xs text-ok">{s.measureQueued}</p>}
        <ErrorNote error={summary.error} />
        {summary.isLoading ? <Spinner /> : !summary.data?.pages.length ? (
          <EmptyState title={s.empty} />
        ) : (
          // Geçmiş düğmesi yalnız ölçülmüş sayfada anlamlı: hiç ölçüm yoksa sütun da yok.
          <Table head={[s.columns.url, s.columns.pageType, s.columns.lcp, s.columns.inp, s.columns.cls, s.columns.measuredAt,
            ...(summary.data.pages.some((p) => p.measured) ? [""] : [])]}>
            {summary.data.pages.map((p) => (
              <tr key={p.url}>
                <Td className="max-w-[24rem]">
                  <span className="block truncate font-mono text-xs" title={p.url}>{adresYolu(p.url)}</span>
                </Td>
                <Td className="text-xs">{p.page_type ? pageTypeName(p.page_type) : tr.common.dash}</Td>
                <Td className="tabular text-xs">{p.measured ? msCell(p.latest?.lcp_ms ?? null) : <Badge tone="neutral">{s.notMeasured}</Badge>}</Td>
                <Td className="tabular text-xs">{p.measured ? msCell(p.latest?.inp_ms ?? null) : tr.common.dash}</Td>
                <Td className="tabular text-xs">{p.measured && p.latest?.cls !== null && p.latest?.cls !== undefined ? ondalik(p.latest.cls) : tr.common.dash}</Td>
                <Td className="whitespace-nowrap text-xs">{p.measured ? tarihSaat(p.latest?.measured_at) : tr.common.dash}</Td>
                {summary.data.pages.some((x) => x.measured) && (
                  <Td>
                    {p.measured && <Button size="sm" variant="ghost" onClick={() => setHistory(p.url)}>{s.historyTitle}</Button>}
                  </Td>
                )}
              </tr>
            ))}
          </Table>
        )}
      </Card>
      {history && <HistoryDialog projectId={projectId} url={history} onClose={() => setHistory(null)} />}
    </div>
  );
}
