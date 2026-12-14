// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Raporlar: her proje için birleşik rapor (CSV/JSON/Excel). PDF bu sürümde kapalıdır; düğmesi nedeniyle
 * birlikte devre dışı görünür. Rapor yalnız mevcut veriden üretilir, siteye istek göndermez.
 * Faz 66 HUD: "rapor montajı" şeması — veri kaynakları → birleşik rapor → çıktı biçimleri. Kaynak listesi raporun sabit
 * içeriğidir (durum değil); PDF yalnız motor açıksa yanar, proje yoksa hat sakin kalır. Stiller `reports-hud.css` (`rpt-`). */
import { useEngineOff, useProjects } from "@/api/hooks";
import { Card, EmptyState, ErrorNote, OffNote, Page, PageHeader, Spinner, Table, Td } from "@/components/ui";
import { ReportButton } from "@/features/reports/ReportButton";
import { tr } from "@/i18n/tr";
import { ProjectCell } from "./shared";
import "./reports-hud.css";
import { LOCALE } from "@/i18n/lang";

const o = tr.overview;
const h = o.reports.hud;

export function ReportsPage() {
  const projects = useProjects();
  const pdfOff = useEngineOff("pdf");
  const rows = [...(projects.data ?? [])].sort((a, b) => a.name.localeCompare(b.name, LOCALE));
  return (
    <Page>
      <PageHeader title={tr.nav.reports} subtitle={o.reports.subtitle} />
      {projects.data && <ReportAssembly projects={rows.length} pdf={!pdfOff} />}
      <Card className="rpt-card">
        {projects.error ? (
          <ErrorNote error={projects.error} />
        ) : !projects.data ? (
          <Spinner />
        ) : rows.length === 0 ? (
          <EmptyState title={o.empty} />
        ) : (
          <Table head={[o.project, <span key="f" className="block text-right">{o.reports.columns.formats}</span>]}>
            {rows.map((p, i) => (
              <tr key={p.id} className="rpt-row hover:bg-panel-2/60" style={{ animationDelay: `${Math.min(i, 8) * 35}ms` }}>
                <Td><ProjectCell id={p.id} name={p.name} domain={p.primary_domain} tab="overview" /></Td>
                <Td className="text-right"><ReportButton projectId={p.id} /></Td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
      {pdfOff && <OffNote>{tr.reports.pdfDisabledHint}</OffNote>}
    </Page>
  );
}

/** Rapor montaj şeması: kaynak çipleri → belge çekirdeği → biçimler. Bant yalnız rapor alınacak proje varsa akar. */
export function ReportAssembly({ projects, pdf }: { projects: number; pdf: boolean }) {
  const live = projects > 0;
  return (
    <section className="rpt-asm hud-panel" data-live={live} aria-label={h.label(h.sources.length, projects, pdf)}>
      <header className="rpt-asm-head">
        <span className="rpt-asm-title">{h.title}</span>
        <span className="rpt-asm-hint">{h.hint}</span>
      </header>
      <div className="rpt-asm-body">
        <div className="rpt-asm-col">
          <span className="rpt-asm-axis">{h.sourcesLabel}</span>
          <ul className="rpt-asm-sources">
            {h.sources.map((s, i) => (
              <li key={s} style={{ animationDelay: `${i * 30}ms` }}>{s}</li>
            ))}
          </ul>
        </div>
        <i className="rpt-asm-belt" aria-hidden />
        <div className="rpt-asm-doc">
          <span className="rpt-asm-sheet" aria-hidden>
            <i /><i /><i /><i />
            <b className="rpt-asm-scan" />
          </span>
          <span className="rpt-asm-doc-title">{h.doc}</span>
          <span className="rpt-asm-doc-n hud-mono">{live ? h.projects(projects) : h.noProjects}</span>
        </div>
        <i className="rpt-asm-belt" aria-hidden />
        <div className="rpt-asm-col">
          <span className="rpt-asm-axis">{h.outputsLabel}</span>
          <ul className="rpt-asm-outputs">
            <li data-on={live}>{h.ready}</li>
            <li data-on={live && pdf}>{pdf ? h.pdfOn : h.pdfOff}</li>
          </ul>
        </div>
      </div>
    </section>
  );
}
