// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Trafik > site ayrıntısı > dizin bölümü (gsc-panel `indeksPanel` ve `motorDizinPaneli`): Google'da üç dizin sayısı
 * yan yana (Faz 55: sitemap'teki sayfalar · URL Denetimi = resmî; bilinen adresler · URL Denetimi; Search Console
 * raporu), indekste olmayan adresler; Bing/Yandex'te motorun kendi dizin sayıları. Okunmamış sayı "henüz okunmadı"
 * yazar, sıfır sayılmaz (kural 6).
 */
import { useState } from "react";
import type { TrafficEngine, TrafficEngineIndex, TrafficEngineReport, TrafficGoogleIndex, TrafficInspection, TrafficSitePages } from "@/api/types";
import { LineChart } from "@/components/LineChart";
import { Badge, Card, Input, Progress, Table, Td } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { gun, once, sayi, tarihSaat } from "@/lib/format";
import { inspectedAtText, knownCounts, readAtText, reportCounts, ScopeBox, ScopeCompare, sitemapCounts } from "./IndexScopes";
import { BarList, COLOR, ENGINE_COLOR, EngineDot, EngineLabel, engineUrl, ExternalButton, ExternalText, Figure, fmt, inspectUrl, isWebUrl, signed, t } from "./shared";

const LIST_LIMIT = 500;

const reasonItems = (reasons: TrafficEngineReport["reasons"]) =>
  reasons.map((x) => ({ label: x.reason || tr.common.dash, value: Number(x.count) || 0 }));

const week = (v: number | null | undefined) => (v === null || v === undefined ? t.engineIndex.noWeek : t.engineIndex.week(signed(v)));

function SubTitle({ children }: { children: string }) {
  return <h4 className="mb-2 text-sm font-medium">{children}</h4>;
}

function last7(s: TrafficInspection): string {
  const l = t.index.last7;
  if (!s.added7 && !s.dropped7) return l.none;
  return [l.prefix, s.added7 ? l.added(sayi(s.added7)) : null, s.dropped7 ? l.dropped(sayi(s.dropped7)) : null].filter(Boolean).join(" ");
}

/** Faz 55: aynı sitenin üç dizin sayısı yan yana — sitemap'teki sayfalar (resmî), bilinen adresler ve Search Console
 * raporu; her biri kendi etiketi ve tarihiyle. Rapor kutusundaki "gsc-panel'den" ve "güncel değil" rozetleri Faz 34'ten. */
function IndexScopesPanel({
  sitePages, known, knownAt, report, reportError,
}: {
  sitePages: TrafficSitePages | null;
  known: TrafficInspection | null;
  knownAt: string | null;
  report: TrafficEngineReport | null;
  reportError: string | null;
}) {
  const b = t.index.reportBox;
  const sc = t.indexScope;
  const hasReport = !!report && report.in_index !== null;
  const readAt = report ? (typeof report.extra?.read_at === "string" ? report.extra.read_at : report.fetched_at) : null;
  return (
    <ScopeCompare>
      <ScopeBox
        scope="sitemap"
        counts={sitePages ? sitemapCounts(sitePages) : null}
        date={sitePages ? inspectedAtText(sitePages.last_inspected_at) : undefined}
      />
      <ScopeBox scope="known" counts={known && known.total ? knownCounts(known) : null} date={known && known.total ? inspectedAtText(known.last_inspected_at ?? knownAt) : undefined}>
        {known && known.total > 0 && <div className="text-xs text-muted">{last7(known)}</div>}
      </ScopeBox>
      <ScopeBox
        scope="report"
        counts={hasReport && report ? reportCounts(report) : null}
        badges={
          report && (
            <>
              {report.source === "gsc-panel" && <Badge tone="info" title={b.importedHint}>{b.imported}</Badge>}
              {report.stale && <Badge tone="warn" title={b.staleHint}>{b.stale(gun(report.report_date ?? report.date))}</Badge>}
            </>
          )
        }
        date={hasReport && report ? [sc.reportDate(gun(report.report_date ?? report.date)), readAtText(readAt)].join(" · ") : undefined}
      >
        {hasReport && report && <div className="text-xs text-muted">{`${b.indexed}: ${week(report.in_index_7)} · ${b.notIndexed}: ${week(report.excluded_7)}`}</div>}
        {reportError && <p className="text-xs text-bad">{b.errorPrefix} {reportError}</p>}
      </ScopeBox>
    </ScopeCompare>
  );
}

/** Search Console raporunun 90 günlük grafiği (kapsam etiketiyle). "Raporu şimdi oku" düğmesi ve canlı ilerleme
 * yukarıdaki "Dizine eklenmeme nedenleri" kartında (Faz 40, IndexReasons.tsx). */
function ReportChart({ r }: { r: TrafficEngineReport }) {
  const b = t.index.reportBox;
  const hist = r.history ?? [];
  if (hist.length < 2 && r.reasons.length === 0) return null;
  return (
    <div className="space-y-2">
      {hist.length > 1 && (
        <div>
          <SubTitle>{b.chart}</SubTitle>
          <LineChart
            dates={hist.map((h) => h.date)}
            height={150}
            shared
            series={[
              { label: b.indexed, color: COLOR.indexed, values: hist.map((h) => h.in_index) },
              { label: b.notIndexed, color: COLOR.excluded, values: hist.map((h) => h.excluded) },
            ]}
          />
        </div>
      )}
      {r.reasons.length > 0 && <p className="text-xs text-muted">{b.reasonsNote(sayi(r.reasons.length))}</p>}
    </div>
  );
}

/** Bilinen adreslerin denetim kapsamı (denetim kuyruğu bu küme üzerinden ilerler). */
function InspectionCoverage({ s, dailyLimit }: { s: TrafficInspection; dailyLimit: number }) {
  const k = t.index.kpi;
  const coverage = s.total ? s.inspected / s.total : 0;
  const daysLeft = Math.ceil((s.total - s.inspected) / Math.max(1, dailyLimit));
  return (
    <div className="min-w-0 max-w-xl">
      <div className="text-xs text-muted">{k.coverage(fmt.pct(coverage))}</div>
      <div className="mt-2">
        <Progress value={coverage} />
      </div>
      <div className="mt-1 text-xs text-muted">{coverage < 1 ? k.daysLeft(daysLeft) : k.allDone}</div>
    </div>
  );
}

function NotIndexedList({ index, property, account }: { index: TrafficGoogleIndex; property: string; account: number }) {
  const [filter, setFilter] = useState("");
  const c = t.index.columns;
  const q = filter.trim().toLocaleLowerCase("tr");
  const rows = index.not_indexed.filter(
    (r) => !q || r.url.toLowerCase().includes(q) || (r.coverage_state ?? "").toLocaleLowerCase("tr").includes(q),
  );
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="text-sm font-medium">{t.index.notIndexedList(sayi(index.not_indexed.length))}</h4>
        <Input type="search" className="w-64" placeholder={t.index.filter} aria-label={t.index.filterLabel} value={filter} onChange={(e) => setFilter(e.target.value)} />
      </div>
      <Table head={[c.url, c.state, c.crawl, "", ""]}>
        {rows.slice(0, LIST_LIMIT).map((r) => {
          const why = [r.robots_state, r.page_fetch_state, r.google_canonical ? t.index.canonical(r.google_canonical) : null].filter(Boolean).join("\n");
          return (
            <tr key={r.url}>
              <Td className="max-w-lg break-all">{isWebUrl(r.url) ? <ExternalText href={r.url}>{r.url}</ExternalText> : r.url}</Td>
              <Td title={why || undefined}>{r.coverage_state ?? r.verdict ?? tr.common.dash}</Td>
              <Td className="whitespace-nowrap">{r.last_crawl_time ? tarihSaat(r.last_crawl_time) : t.index.neverCrawled}</Td>
              <Td>{r.dropped_at && <Badge tone="bad">{t.index.dropped(once(r.dropped_at))}</Badge>}</Td>
              <Td>
                <ExternalButton variant="ghost" href={inspectUrl(property, r.url, account)}>{t.index.inspect}</ExternalButton>
              </Td>
            </tr>
          );
        })}
      </Table>
      {rows.length > LIST_LIMIT && <p className="text-xs text-muted">{t.index.listLimit(sayi(LIST_LIMIT))}</p>}
    </div>
  );
}

export function GoogleIndexCard({
  index, sitePages, property, account, reportError,
}: {
  index: TrafficGoogleIndex;
  sitePages: TrafficSitePages | null;
  property: string;
  account: number;
  reportError: string | null;
}) {
  const s = index.summary;
  const fromGscPanel = index.history.some((h) => h.source === "gsc-panel");
  const status = index.last_inspected_at
    ? t.index.lastRun(tarihSaat(index.last_inspected_at), sayi(index.today_inspected), sayi(index.daily_limit))
    : t.index.never;
  return (
    <Card
      title={
        <span className="inline-flex items-center gap-2">
          <EngineDot engine="google" />
          {t.index.title}
        </span>
      }
      actions={
        <>
          <span className="text-xs text-muted">{status}</span>
          <ExternalButton href={engineUrl("google", property, "index", account)}>{t.index.report}</ExternalButton>
        </>
      }
    >
      <div className="space-y-5">
        <IndexScopesPanel sitePages={sitePages} known={s} knownAt={index.last_inspected_at} report={index.report} reportError={reportError} />
        {index.report && index.report.in_index !== null && <ReportChart r={index.report} />}
        {!s || !s.total ? (
          <p className="text-sm text-muted">{t.index.noUrls}</p>
        ) : (
          <>
            <InspectionCoverage s={s} dailyLimit={index.daily_limit} />
            <div className="grid gap-5 xl:grid-cols-2">
              {index.distribution.length > 0 && (
                <div>
                  <SubTitle>{t.index.distribution}</SubTitle>
                  <BarList
                    items={index.distribution.map((d) => ({
                      label: d.coverage ?? tr.common.dash,
                      value: d.n,
                      prefix: d.verdict === "PASS" ? "✓" : d.verdict ? "✕" : "…",
                    }))}
                  />
                </div>
              )}
              {index.history.length > 1 && (
                <div>
                  <SubTitle>{t.index.history}</SubTitle>
                  <LineChart
                    dates={index.history.map((h) => h.date)}
                    height={150}
                    series={[{ label: t.index.historyIndexed, color: COLOR.indexed, values: index.history.map((h) => h.indexed) }]}
                  />
                  {fromGscPanel && <p className="mt-1 text-xs text-muted">{t.indexScope.historyGscPanel}</p>}
                </div>
              )}
            </div>
            {index.not_indexed.length > 0 && <NotIndexedList index={index} property={property} account={account} />}
          </>
        )}
        <p className="text-xs text-muted">{t.index.note}</p>
      </div>
    </Card>
  );
}

/** Bing ve Yandex: motorun kendi dizin sayıları, 90 günlük grafik ve (Yandex) aramadan çıkma nedenleri. */
export function EngineIndexCard({ engine, report: r, site }: { engine: TrafficEngine; report: TrafficEngineIndex; site: string }) {
  const e = t.engineIndex;
  const yandex = engine === "yandex";
  const x = r.extra ?? {};
  const num = (k: string) => {
    const v = x[k];
    return typeof v === "number" ? v : null;
  };
  const hist = r.history ?? [];
  const reasons = r.reasons ?? [];
  return (
    <Card
      title={<EngineLabel engine={engine}>{e.title(t.engines[engine])}</EngineLabel>}
      actions={
        <>
          <span className="text-xs text-muted">{r.fetched_at ? e.readAt(once(r.fetched_at)) : e.notRead}</span>
          <ExternalButton href={engineUrl(engine, site, "index")}>{t.tools[engine]}</ExternalButton>
        </>
      }
    >
      {r.in_index === null || r.in_index === undefined ? (
        <p className="text-sm text-muted">{e.missing}</p>
      ) : (
        <div className="space-y-5">
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <Figure label={yandex ? e.inSearch : e.inIndex} value={sayi(r.in_index)} hint={week(r.in_index_7)} />
            {yandex ? (
              <>
                <Figure label={e.excluded} value={sayi(r.excluded)} hint={week(r.excluded_7)} />
                <Figure label={e.sqi} value={sayi(num("sqi"))} />
                <Figure label={e.quota} value={sayi(num("daily_quota"))} />
              </>
            ) : (
              <>
                <Figure label={e.crawled} value={sayi(num("crawled"))} hint={e.crawlHint(sayi(num("crawl_errors")), sayi(num("code_4xx")), sayi(num("code_5xx")))} />
                <Figure label={e.robots} value={sayi(num("blocked_by_robots"))} />
                <Figure label={e.inlinks} value={sayi(num("inlinks"))} />
              </>
            )}
          </div>
          {(hist.length > 1 || reasons.length > 0) && (
            <div className="grid gap-5 xl:grid-cols-2">
              {hist.length > 1 && (
                <div>
                  <SubTitle>{yandex ? e.chartSearch : e.chartIndex}</SubTitle>
                  <LineChart
                    dates={hist.map((h) => h.date)}
                    height={150}
                    series={[{ label: t.engines[engine], color: ENGINE_COLOR[engine], values: hist.map((h) => h.in_index) }]}
                  />
                </div>
              )}
              {reasons.length > 0 && (
                <div>
                  <SubTitle>{e.reasons}</SubTitle>
                  <BarList items={reasonItems(reasons)} />
                </div>
              )}
            </div>
          )}
        </div>
      )}
      <p className="mt-3 text-xs text-muted">{e.note[engine]}</p>
    </Card>
  );
}
