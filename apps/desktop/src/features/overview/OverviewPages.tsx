// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Tüm projeler özeti: Görseller, GEO, Performans, Güvenlik, UI Testleri. Her satır bir proje; ayrıntı proje
 * sekmesindedir. GEO, Performans, Güvenlik ve UI Testleri Site Kontrolleri'nin sekmeleridir (SiteChecksPage.tsx). Ölçülmemiş değer "—" gösterilir, taranmamış proje sorunsuz sayılmaz (kural 6). */
import type { ReactNode } from "react";
import { useCrawlOverview, useEngineOff, useOverview } from "@/api/hooks";
import type { OverviewArea, OverviewRows, SecurityOverviewRow } from "@/api/types";
import { Badge, Card, EmptyState, ErrorNote, OffNote, Page, PageHeader, Spinner, Table, Td } from "@/components/ui";
import { ImageAudit, imageState } from "./ImageAudit";
import { tr } from "@/i18n/tr";
import { ondalik, once, sayi, tarihSaat } from "@/lib/format";
import { Count, Note, ProjectCell, Ratio, ScanAllButton } from "./shared";
import "./images-hud.css";

const o = tr.overview;

function When({ iso, empty = o.notScanned }: { iso: string | null; empty?: string }) {
  if (!iso) return <Badge tone="neutral">{empty}</Badge>;
  return <span className="whitespace-nowrap text-xs" title={tarihSaat(iso)}>{once(iso)}</span>;
}

/** GEO ve güvenlik taramaları gece taramasından sonra haftada bir kuyruğa alınır; gece taraması kapalıysa
 * kendiliğinden yenilenmez ve not bunu söyler. */
function WeeklyNote({ extra }: { extra?: string }) {
  const nightly = useCrawlOverview().data?.freshness.nightly_enabled;
  const text = nightly === false ? o.weeklyNoteOff : o.weeklyNote;
  return <Note>{extra ? `${text} ${extra}` : text}</Note>;
}

function DaysBadge({ days, title }: { days: number; title?: string }) {
  return <Badge tone={days < 14 ? "bad" : days < 30 ? "warn" : "ok"} title={title}>{o.security.tlsDays(days)}</Badge>;
}

/** Sertifika: güvenlik taramasının sonucu; tarama ya da TLS verisi yoksa günlük SSL kontrolü. İkisi de yoksa "—". */
function TlsCell({ r }: { r: SecurityOverviewRow }) {
  if (r.scanned_at !== null && r.tls_unreachable) return <Badge tone="bad">{o.security.tlsUnreachable}</Badge>;
  if (r.scanned_at !== null && r.tls_min_days !== null && r.tls_min_days !== undefined) return <DaysBadge days={r.tls_min_days} />;
  if (r.tls_daily_checked_at) {
    const hint = o.security.tlsDailyHint(tarihSaat(r.tls_daily_checked_at));
    if (r.tls_daily_error) return <Badge tone="bad" title={`${hint} · ${r.tls_daily_error}`}>{o.security.tlsError}</Badge>;
    if (r.tls_daily_days !== null && r.tls_daily_days !== undefined) return <DaysBadge days={r.tls_daily_days} title={hint} />;
  }
  return <span className="text-muted">{tr.common.dash}</span>;
}

function msCell(v: number | null) {
  return v === null ? tr.common.dash : `${sayi(Math.round(v))} ms`;
}

/** Site Kontrolleri sekmesinde (`embedded`) sayfa başlığı çizilmez; açıklama ve toplu işlem sekmenin üstünde durur. */
export interface OverviewProps {
  embedded?: boolean;
}

/** Ortak iskelet: başlık, toplu işlem, tablo, yükleme/hata/boş durumları ve açıklama. */
function OverviewPage<A extends OverviewArea>({ area, title, subtitle, head, row, actions, notes, offText, embedded, summary, rowState, className }: OverviewProps & {
  area: A;
  title: string;
  subtitle: string;
  head: ReactNode[];
  row: (r: OverviewRows[A]) => ReactNode;
  actions?: (projects: number) => ReactNode;
  notes?: ReactNode;
  /** Motor kapalıyken gösterilecek açıklama (varsayılan: dış bağlantı bu sürümde kapalı). */
  offText?: string;
  /** Faz 66: tablonun üstünde satırlardan hesaplanan özet (ör. görsel sorunu dağılımı). */
  summary?: (rows: OverviewRows[A][]) => ReactNode;
  /** Satırın durum şeridi için `data-state` (yalnız ölçülmüş veriden). */
  rowState?: (r: OverviewRows[A]) => string;
  /** Sayfaya özel görünüm kapsamı (Page içeriği). */
  className?: string;
}) {
  const q = useOverview(area);
  const rows = q.data?.rows ?? [];
  const body = (
    <>
      {q.data && !q.data.engine_enabled && <OffNote>{offText ?? o.engineOff}</OffNote>}
      {summary && rows.length > 0 && summary(rows)}
      <Card>
        {/* Veri gelmeden (oturum hazırlanırken sorgu henüz başlamamışken de) "proje yok" denmez. */}
        {q.error ? (
          <ErrorNote error={q.error} />
        ) : !q.data ? (
          <Spinner />
        ) : rows.length === 0 ? (
          <EmptyState title={o.empty} />
        ) : (
          <Table head={head}>
            {rows.map((r) => (
              <tr key={r.project_id} className="hover:bg-panel-2/60" data-state={rowState?.(r)}>
                {row(r)}
              </tr>
            ))}
          </Table>
        )}
      </Card>
      {notes}
    </>
  );
  if (embedded) {
    return (
      <div className="space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <p className="min-w-0 flex-[1_1_20rem] text-sm text-muted">{subtitle}</p>
          {q.data && actions && <div className="flex flex-wrap items-center gap-2">{actions(rows.length)}</div>}
        </div>
        {body}
      </div>
    );
  }
  return (
    <Page className={className}>
      <PageHeader title={title} subtitle={subtitle} actions={q.data && actions?.(rows.length)} />
      {body}
    </Page>
  );
}

export function ImagesOverviewPage() {
  const c = o.images.columns;
  return (
    <OverviewPage
      area="images"
      className="img-hud-page"
      title={tr.nav.images}
      subtitle={o.images.subtitle}
      head={[o.project, c.total, c.fetched, c.missing, c.large, c.wrongFormat, c.duplicate, c.missingAlt, c.missingOg,
        <span key="orphan" title={o.images.orphanHint}>{c.orphan}</span>]}
      actions={(n) => <ScanAllButton area="images" projects={n} label={o.images.fetchAll} confirmBody={o.images.confirmBody} />}
      rowState={imageState}
      row={(r) => (
        <>
          <Td><ProjectCell id={r.project_id} name={r.name} domain={r.domain} tab="images" /></Td>
          <Td className="tabular">{r.crawled === false ? <Badge tone="neutral">{o.notMeasured}</Badge> : sayi(r.total)}</Td>
          <Td className="tabular">
            {r.fetched === 0 ? <Badge tone="neutral">{o.notMeasured}</Badge> : sayi(r.fetched)}
            {r.fetched > 0 && r.total > 0 && (
              <span className="img-hud-cov-bar" aria-hidden><i style={{ width: `${Math.min(100, (r.fetched / r.total) * 100)}%` }} /></span>
            )}
          </Td>
          <Td><Count value={r.counts.missing} /></Td>
          <Td><Count value={r.counts.large} tone="warn" /></Td>
          <Td><Count value={r.counts.wrong_format} tone="warn" /></Td>
          <Td><Count value={r.counts.duplicate} tone="warn" /></Td>
          <Td><Count value={r.counts.missing_alt} tone="warn" /></Td>
          <Td><Count value={r.counts.missing_og} tone="warn" /></Td>
          <Td><Count value={r.counts.orphan} tone="plain" /></Td>
        </>
      )}
      notes={<Note>{o.images.fetchNote}</Note>}
      summary={(rows) => <ImageAudit rows={rows} />}
    />
  );
}

export function GeoOverviewPage({ embedded }: OverviewProps) {
  const c = o.geo.columns;
  return (
    <OverviewPage
      embedded={embedded}
      area="geo"
      title={tr.nav.geo}
      subtitle={o.geo.subtitle}
      head={[o.project, o.lastScan, c.robotsBlocked, c.probeBlocked, c.llms, c.qa, c.author, c.date]}
      actions={(n) => <ScanAllButton area="geo" projects={n} />}
      row={(r) => (
        <>
          <Td><ProjectCell id={r.project_id} name={r.name} domain={r.domain} tab="geo" /></Td>
          <Td><When iso={r.scanned_at} /></Td>
          <Td><Count value={r.robots_blocked} tone="warn" /></Td>
          <Td><Count value={r.probe_blocked} /></Td>
          <Td><Ratio n={r.llms_present} total={r.llms_hosts} text={o.geo.ofHosts} /></Td>
          <Td><Ratio n={r.qa_pages} total={r.entity_pages} text={o.geo.ofPages} /></Td>
          <Td><Ratio n={r.author_pages} total={r.entity_pages} text={o.geo.ofPages} /></Td>
          <Td><Ratio n={r.date_pages} total={r.entity_pages} text={o.geo.ofPages} /></Td>
        </>
      )}
      notes={<WeeklyNote />}
    />
  );
}

export function SecurityOverviewPage({ embedded }: OverviewProps) {
  const c = o.security.columns;
  return (
    <OverviewPage
      embedded={embedded}
      area="security"
      title={tr.nav.security}
      subtitle={o.security.subtitle}
      head={[o.project, o.lastScan, c.headers, c.cookies, c.cors, c.exposed, c.tls]}
      actions={(n) => <ScanAllButton area="security" projects={n} />}
      row={(r) => (
        <>
          <Td><ProjectCell id={r.project_id} name={r.name} domain={r.domain} tab="security" /></Td>
          <Td><When iso={r.scanned_at} /></Td>
          <Td><Count value={r.headers_missing} tone="warn" /></Td>
          <Td><Count value={r.cookies_weak} tone="warn" /></Td>
          <Td><Count value={r.cors_reflected} /></Td>
          <Td><Count value={r.exposed} /></Td>
          <Td><TlsCell r={r} /></Td>
        </>
      )}
      notes={<WeeklyNote extra={o.security.passiveNote} />}
    />
  );
}

export function PerformanceOverviewPage({ embedded }: OverviewProps) {
  const c = o.performance.columns;
  return (
    <OverviewPage
      embedded={embedded}
      area="performance"
      title={tr.nav.performance}
      subtitle={o.performance.subtitle}
      head={[o.project, c.measuredAt, c.pages, c.measured, c.lcp, c.inp, c.cls]}
      row={(r) => (
        <>
          <Td><ProjectCell id={r.project_id} name={r.name} domain={r.domain} tab="performance" /></Td>
          <Td><When iso={r.last_measured_at} empty={o.notMeasured} /></Td>
          <Td className="tabular">{sayi(r.pages)}</Td>
          <Td><Count value={r.measured} tone="plain" /></Td>
          <Td className="tabular">{msCell(r.worst_lcp_ms)}</Td>
          <Td className="tabular">{msCell(r.worst_inp_ms)}</Td>
          <Td className="tabular">{r.worst_cls === null ? tr.common.dash : ondalik(r.worst_cls)}</Td>
        </>
      )}
    />
  );
}

/** Tarayıcı yoksa toplu çalıştırma düğmesi de gösterilmez (işler bilinen hatayla biterdi). */
function UiTestRunAll({ projects }: { projects: number }) {
  const off = useEngineOff("uitest");
  if (off) return null;
  return <ScanAllButton area="uitest" projects={projects} label={o.uitest.runAll} confirmBody={o.uitest.confirmBody} />;
}

export function UiTestsOverviewPage({ embedded }: OverviewProps) {
  const c = o.uitest.columns;
  return (
    <OverviewPage
      embedded={embedded}
      area="uitest"
      title={tr.nav.uitests}
      subtitle={o.uitest.subtitle}
      head={[o.project, c.runAt, c.results, c.failed, c.overflow, c.contrast, c.console, c.coverage, c.stale]}
      offText={o.uitest.engineOff}
      actions={(n) => <UiTestRunAll projects={n} />}
      notes={<Note>{o.uitest.note}</Note>}
      row={(r) => (
        <>
          <Td><ProjectCell id={r.project_id} name={r.name} domain={r.domain} tab="ui" /></Td>
          <Td><When iso={r.run_at} empty={o.notRun} /></Td>
          <Td><Count value={r.results} tone="plain" /></Td>
          <Td><Count value={r.failed} /></Td>
          <Td><Count value={r.overflow} tone="warn" /></Td>
          <Td><Count value={r.contrast_issues} tone="warn" /></Td>
          <Td><Count value={r.console_errors} tone="warn" /></Td>
          <Td className="text-xs">{tr.uitest.coverage.approvedPct(r.coverage_approved_pct)}</Td>
          <Td><Count value={r.coverage_stale} tone="warn" /></Td>
        </>
      )}
    />
  );
}
