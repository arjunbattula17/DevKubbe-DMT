// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Trafik > Dizin (gsc-panel widget'ının Dizin sekmesi): eksik sayfaları dizine ekleme kutusu, motorlara göre dizin
 * özeti, motor notları ve site tablosu. Satıra tıklayınca sitenin ayrıntısı dizin bölümünde açılır. Okunmamış sayı
 * "henüz okunmadı" yazar, sıfır sayılmaz (kural 6). Faz 55: Google'ın üç dizin sayısı (sitemap = resmî, bilinen
 * adresler, Search Console raporu) yan yana ve etiketli.
 */
import { Send } from "lucide-react";
import { type ReactNode, useState } from "react";
import { useTrafficIndex, useTrafficIndexNow } from "@/api/hooks";
import type { TrafficEngine, TrafficEngineFilter, TrafficIndexOverview, TrafficIndexSite, TrafficJobsResult } from "@/api/types";
import { JobWatch } from "@/components/JobWatch";
import { Badge, Button, Card, ErrorNote, Spinner, Table, Td } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { gun, sayi, tarihSaat } from "@/lib/format";
import {
  type IndexScope,
  inspectedAtText,
  knownCounts,
  readAtText,
  reportCounts,
  ScopeBox,
  ScopeCompare,
  scopeHint,
  ScopeTag,
  scopeTitle,
  sitemapCounts,
} from "./IndexScopes";
import { COLOR, EngineLabel, fmt, Stack, t } from "./shared";
import { IndexFunnel, QuotaBar } from "./TrafficTabsHud";

const REFRESH = [["traffic"]] as const;
const it = t.indexTab;

/** 7 günlük değişim: dizindeki sayıda artış iyi, hariç tutulanda azalış iyi. */
export function WeekChange({ value, inverse = false }: { value: number | null | undefined; inverse?: boolean }) {
  if (value === null || value === undefined) return <span className="text-xs text-muted">{t.engineIndex.noWeek}</span>;
  if (!value) return <span className="text-xs text-muted">{it.summary.weekZero}</span>;
  const good = value > 0 !== inverse;
  return (
    <span className={cn("tabular whitespace-nowrap text-xs font-medium", good ? "text-ok" : "text-bad")}>
      {it.summary.week(value > 0 ? "▲" : "▼", sayi(Math.abs(value)))}
    </span>
  );
}

// ---- dizine ekleme ----------------------------------------------------------------------------------------------

function SubmitCard({ d, admin }: { d: TrafficIndexOverview; admin: boolean }) {
  const s = it.submit;
  const run = useTrafficIndexNow();
  const [jobs, setJobs] = useState<TrafficJobsResult["jobs"]>([]);
  const rows = d.engines.flatMap((e) => {
    const x = d.submit[e];
    return x ? [{ engine: e, x }] : [];
  });
  return (
    <Card
      title={s.title}
      actions={
        admin && (
          <Button
            variant="primary"
            icon={<Send className="size-4" />}
            busy={run.isPending}
            title={s.buttonHint}
            onClick={() => run.mutate(undefined, { onSuccess: (r) => setJobs(r.jobs) })}
          >
            {s.button}
          </Button>
        )
      }
    >
      <div className="divide-y divide-line">
        {rows.map(({ engine, x }) => {
          const b = x.last_batch;
          return (
            <div key={engine} className="flex flex-wrap items-baseline gap-x-4 gap-y-1 py-2 text-sm first:pt-0">
              <span className="w-20 shrink-0">
                <EngineLabel engine={engine} />
              </span>
              <span className="font-medium">{x.pending === null ? s.pendingUnknown : s.pending(sayi(x.pending))}</span>
              <span className="tabular rounded-full bg-panel-2 px-2 py-0.5 text-xs" title={engine === "google" ? s.todayHintGoogle : s.todayHintEngine(x.sites ?? 0)}>
                {s.today(sayi(x.used), sayi(x.limit))}
              </span>
              <QuotaBar used={x.used} limit={x.limit} />
              {x.remaining !== undefined && <span className="text-xs text-muted">{s.remaining(sayi(x.remaining))}</span>}
              <span className={cn("text-xs", b?.status === "failed" ? "text-bad" : "text-muted")}>
                {b
                  ? s.lastBatch(tarihSaat(b.finished_at ?? b.created_at), sayi(b.sent_count), sayi(b.url_count), s.batchStatus[b.status] ?? b.status)
                  : s.noBatch}
                {b?.error_tr ? ` · ${b.error_tr}` : ""}
              </span>
            </div>
          );
        })}
      </div>
      <ErrorNote error={run.error} />
      {jobs.map((j) => (
        <div key={j.job_id} className="mt-2 space-y-1">
          {!j.created && <p className="text-xs text-muted">{t.actions.alreadyQueued}</p>}
          <JobWatch jobId={j.job_id} refresh={REFRESH} queuedText={t.queued} />
        </div>
      ))}
      <p className="mt-2 text-xs text-muted">{d.submit.auto_approve ? s.auto : s.manual}</p>
    </Card>
  );
}

// ---- özet -----------------------------------------------------------------------------------------------------

/** Bilinen adreslerin dört parçalı dağılımı (dizinde / dizinde değil / Google bilmiyor / denetlenmedi). */
function KnownBar({ d }: { d: TrafficIndexOverview }) {
  const s = it.summary;
  const x = d.totals;
  const parts = [
    { key: "indexed", label: s.indexed, value: x.indexed, color: COLOR.indexed },
    { key: "not", label: s.notIndexed, value: x.not_indexed, color: COLOR.excluded },
    { key: "unknown", label: s.unknown, value: x.unknown, color: COLOR.unknown, hint: s.unknownHint },
    { key: "pending", label: s.pending, value: x.pending, color: COLOR.pending, hint: s.pendingHint },
  ];
  const l7 = t.index.last7;
  return (
    <div className="space-y-1.5">
      <div
        className="flex h-2.5 w-full gap-0.5 overflow-hidden rounded-full bg-panel-2"
        role="img"
        aria-label={parts.map((p) => `${p.label} ${sayi(p.value)}`).join(", ")}
      >
        {parts.map((p) => (p.value > 0 ? <span key={p.key} style={{ flexGrow: p.value, background: p.color }} title={`${p.hint ?? p.label}: ${sayi(p.value)}`} /> : null))}
      </div>
      <div className="flex flex-wrap justify-between gap-x-4 gap-y-1 text-xs text-muted">
        <span>
          {!x.added7 && !x.dropped7 ? (
            l7.none
          ) : (
            <>
              {`${l7.prefix} `}
              {x.added7 > 0 && <span className="text-ok">{l7.added(sayi(x.added7))}</span>}
              {x.added7 > 0 && x.dropped7 > 0 && " · "}
              {x.dropped7 > 0 && <span className="text-bad">{l7.dropped(sayi(x.dropped7))}</span>}
            </>
          )}
        </span>
        {x.total > 0 && <span>{s.coverage(fmt.pct(x.inspected / x.total))}</span>}
      </div>
    </div>
  );
}

/** Faz 55: Google'ın üç dizin sayısı yan yana — sitemap'teki sayfalar (resmî), bilinen adresler ve Search Console
 * raporu; her biri etiketi, site sayısı ve tarihiyle. */
function GoogleSummary({ d }: { d: TrafficIndexOverview }) {
  const s = it.summary;
  const sm = d.sitemap_totals ?? null;
  const report = d.engine_totals.google;
  const stale = d.sites.some((site) => site.reports.google?.stale);
  const sitesNote = (n: number) => s.reportSites(n, d.sites.filter((x) => x.engines.includes("google")).length);
  return (
    <ScopeCompare>
      <ScopeBox
        scope="sitemap"
        counts={sm ? { indexed: sm.indexed, notIndexed: sm.inspected - sm.indexed - sm.unknown, unknown: sm.unknown, pending: sm.total - sm.inspected, total: sm.total } : null}
        date={sm ? [sitesNote(sm.sites), inspectedAtText(sm.last_inspected_at)].join(" · ") : undefined}
      />
      <ScopeBox scope="known" counts={d.totals.total ? knownCounts(d.totals) : null} date={d.totals.total ? inspectedAtText(d.totals.last_inspected_at) : undefined}>
        {d.totals.total > 0 && <KnownBar d={d} />}
      </ScopeBox>
      <ScopeBox
        scope="report"
        counts={report ? reportCounts(report) : null}
        badges={stale && <Badge tone="warn" title={t.index.reportBox.staleHint}>{s.reportStale}</Badge>}
        date={
          report
            ? [s.reportSites(report.read, report.sites), report.last_read_at ? readAtText(report.last_read_at) : null, report.oldest_date ? t.indexScope.oldestDate(gun(report.oldest_date)) : null]
                .filter(Boolean)
                .join(" · ")
            : undefined
        }
      />
    </ScopeCompare>
  );
}

function EngineRows({ d }: { d: TrafficIndexOverview }) {
  const s = it.summary;
  const sc = t.indexScope;
  const sm = d.sitemap_totals ?? null;
  return (
    <div className="space-y-2">
      <h4 className="text-sm font-medium">{d.engines.length > 1 ? s.engines : t.engineIndex.title(t.engines[d.engines[0] ?? "google"])}</h4>
      <div className="divide-y divide-line">
        {d.engines.map((e) => {
          const x = d.engine_totals[e];
          // Google satırı: resmî sayı (sitemap'teki sayfalar · URL Denetimi); yoksa rapor, o da yoksa bilinen adresler.
          if (e === "google" && sm && sm.inspected > 0) {
            return (
              <div key={e} className="grid grid-cols-[6rem_minmax(5rem,auto)_minmax(8rem,auto)_1fr] items-baseline gap-x-4 py-2 text-sm">
                <EngineLabel engine={e} />
                <span className="tabular text-right text-base font-semibold">{sayi(sm.indexed)}</span>
                <span className="text-xs text-muted">{sc.sitemapPages(sayi(sm.indexed), sayi(sm.total))}</span>
                <ScopeTag scope="sitemap" short className="text-xs text-muted" />
              </div>
            );
          }
          const estimate = !x && e === "google" && d.totals.inspected > 0;
          return (
            <div key={e} className="grid grid-cols-[6rem_minmax(5rem,auto)_minmax(8rem,auto)_1fr] items-baseline gap-x-4 py-2 text-sm">
              <EngineLabel engine={e} />
              <span className="tabular text-right text-base font-semibold">{x ? sayi(x.in_index) : estimate ? sayi(d.totals.indexed) : tr.common.dash}</span>
              {x ? <WeekChange value={x.in_index_7} /> : <span className="text-xs text-muted">{estimate ? s.estimate : t.engineIndex.notRead}</span>}
              <span className="text-xs text-muted">
                {e === "google" && (x || estimate) ? <ScopeTag scope={x ? "report" : "known"} short /> : null}
                {e === "google" && x && " · "}
                {x ? (x.excluded !== null ? s.excluded(sayi(x.excluded), e === "yandex") : s.reportSites(x.read, x.sites)) : ""}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function SummaryCard({ d }: { d: TrafficIndexOverview }) {
  return (
    <Card title={it.summary.title}>
      <div className="space-y-6">
        {d.engines.includes("google") && <GoogleSummary d={d} />}
        <EngineRows d={d} />
      </div>
      <div className="mt-4 space-y-1.5 border-t border-line pt-3">
        {d.engines.map((e) => (
          <p key={e} className="flex gap-2 text-xs text-muted">
            <span className="shrink-0 pt-px">
              <EngineLabel engine={e} />
            </span>
            <span>{it.notes[e]}</span>
          </p>
        ))}
      </div>
    </Card>
  );
}

// ---- site tablosu ----------------------------------------------------------------------------------------------

function EngineCell({ s, engine }: { s: TrafficIndexSite; engine: Exclude<TrafficEngine, "google"> }) {
  if (!s.engines.includes(engine)) return <div className="text-right text-muted">{tr.common.dash}</div>;
  const r = s.reports[engine];
  if (!r || r.in_index === null) return <div className="text-right text-xs text-muted">{t.engineIndex.notRead}</div>;
  return <Stack main={sayi(r.in_index)} sub={r.excluded !== null ? it.summary.excluded(sayi(r.excluded), engine === "yandex") : <WeekChange value={r.in_index_7} />} />;
}

function SitesTable({ d, onOpenSite }: { d: TrafficIndexOverview; onOpenSite: (id: number) => void }) {
  const c = it.table.columns;
  const google = d.engines.includes("google");
  const bing = d.engines.includes("bing");
  const yandex = d.engines.includes("yandex");
  const head = (scope: IndexScope, label: string) => (
    <span title={scopeHint(scope)} className="cursor-help underline decoration-dotted underline-offset-2">
      {label}
    </span>
  );
  const cols: { label: ReactNode; numeric?: boolean }[] = [
    { label: c.site },
    ...(google
      ? [
          { label: head("sitemap", c.sitemap), numeric: true },
          { label: head("known", c.google), numeric: true },
          { label: head("report", c.report), numeric: true },
        ]
      : []),
    ...(bing ? [{ label: c.bing, numeric: true }] : []),
    ...(yandex ? [{ label: c.yandex, numeric: true }] : []),
    ...(google ? [{ label: c.week }, { label: c.pending, numeric: true }, { label: c.reason }] : []),
  ];
  const l7 = t.index.last7;
  return (
    <Card title={it.table.title}>
      <div className="trf-grid">
      <Table
        head={cols.map((x) => x.label)}
        numeric={cols.flatMap((x, i) => (x.numeric ? [i] : []))}
        empty={d.sites.length === 0 ? <p className="px-3 py-6 text-center text-sm text-muted">{it.table.empty}</p> : undefined}
      >
        {d.sites.map((s) => {
          const g = s.engines.includes("google");
          const report = s.reports.google;
          const reason = s.reasons[0];
          return (
            <tr
              key={s.project_id}
              tabIndex={0}
              className="cursor-pointer hover:bg-panel-2 focus:bg-panel-2 focus:outline-none"
              onClick={() => onOpenSite(s.project_id)}
              onKeyDown={(e) => {
                if (e.key === "Enter") onOpenSite(s.project_id);
              }}
            >
              <Td className="min-w-44">
                <div className="font-medium">{s.name}</div>
                {s.domain && <div className="text-xs text-muted">{s.domain}</div>}
              </Td>
              {google && (
                <>
                  <Td>
                    {!g ? (
                      <div className="text-right text-muted">{tr.common.dash}</div>
                    ) : s.site_pages && s.site_pages.inspected > 0 ? (
                      <div title={scopeTitle("sitemap", sitemapCounts(s.site_pages), inspectedAtText(s.site_pages.last_inspected_at))}>
                        <Stack
                          main={sayi(s.site_pages.indexed)}
                          sub={it.table.notIndexedOf(sayi(sitemapCounts(s.site_pages).notIndexed), sayi(s.site_pages.total))}
                        />
                      </div>
                    ) : (
                      <div className="text-right text-xs text-muted">{s.site_pages ? it.table.noInspection : t.indexScope.notMeasured}</div>
                    )}
                  </Td>
                  <Td>
                    {!g ? (
                      <div className="text-right text-muted">{tr.common.dash}</div>
                    ) : (
                      <div title={s.inspected ? scopeTitle("known", knownCounts(s), inspectedAtText(s.last_inspected_at)) : undefined}>
                        <Stack
                          main={s.inspected ? sayi(s.indexed) : tr.common.dash}
                          sub={s.inspected ? it.table.notIndexedOf(sayi(s.not_indexed), sayi(s.total)) : s.total ? it.table.noInspection : it.table.noUrls}
                        />
                      </div>
                    )}
                  </Td>
                  <Td>
                    {!g ? (
                      <div className="text-right text-muted">{tr.common.dash}</div>
                    ) : report && report.in_index !== null ? (
                      <div title={scopeTitle("report", reportCounts(report), [t.indexScope.reportDate(gun(report.report_date ?? report.date)), readAtText(report.fetched_at)].join(" · "))}>
                        <Stack
                          main={sayi(report.in_index)}
                          sub={[report.excluded !== null ? it.table.notIndexedN(sayi(report.excluded)) : null, gun(report.report_date ?? report.date)].filter(Boolean).join(" · ")}
                        />
                      </div>
                    ) : (
                      <div className="text-right text-xs text-muted">{t.engineIndex.notRead}</div>
                    )}
                  </Td>
                </>
              )}
              {bing && (
                <Td>
                  <EngineCell s={s} engine="bing" />
                </Td>
              )}
              {yandex && (
                <Td>
                  <EngineCell s={s} engine="yandex" />
                </Td>
              )}
              {google && (
                <>
                  <Td className="whitespace-nowrap text-xs">
                    {!g ? null : !s.added7 && !s.dropped7 ? (
                      <span className="text-muted">{tr.common.dash}</span>
                    ) : (
                      <>
                        {s.added7 > 0 && <span className="text-ok">{l7.added(sayi(s.added7))}</span>}
                        {s.added7 > 0 && s.dropped7 > 0 && " · "}
                        {s.dropped7 > 0 && <span className="text-bad">{l7.dropped(sayi(s.dropped7))}</span>}
                      </>
                    )}
                  </Td>
                  <Td>
                    {g && (
                      <Stack
                        main={sayi(s.pending)}
                        sub={s.pending ? it.table.daysLeft(s.days_left) : s.total ? it.table.allDone : it.table.noUrls}
                      />
                    )}
                  </Td>
                  <Td className="max-w-64 text-xs">
                    {reason && (
                      <span title={reason.coverage ?? undefined}>
                        <span className="font-medium">{reason.coverage ?? tr.common.dash}</span>
                        {` · ${it.table.reasonCount(sayi(reason.n))}`}
                      </span>
                    )}
                  </Td>
                </>
              )}
            </tr>
          );
        })}
      </Table>
      </div>
      <p className="mt-2 text-xs text-muted">{it.table.hint}</p>
    </Card>
  );
}

export function IndexTab({ engine, admin, onOpenSite }: { engine: TrafficEngineFilter; admin: boolean; onOpenSite: (projectId: number) => void }) {
  const q = useTrafficIndex(engine);
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorNote error={q.error} />;
  const d = q.data;
  if (!d) return null;
  if (d.engines.length === 0) {
    return (
      <Card>
        <p className="text-sm text-muted">{t.empty.noSites}</p>
      </Card>
    );
  }
  return (
    <div className="trf-tab space-y-5">
      <IndexFunnel d={d} />
      <SubmitCard d={d} admin={admin} />
      <SummaryCard d={d} />
      <SitesTable d={d} onOpenSite={onOpenSite} />
    </div>
  );
}
