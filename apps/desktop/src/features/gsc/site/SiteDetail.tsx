// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Trafik > site ayrıntısı (Faz 33): üst sekme şeridi + sol menüdeki alt sayfalarla aynı 9 bölüm arasında geçiş.
 * Eski SiteDetail.tsx'in tek-sayfa düzeni yerine bölümlere ayrıldı; veri çekimi bölüm başına yapılır. */
import { ArrowLeft } from "lucide-react";
import { useTrafficSite } from "@/api/hooks";
import type { TrafficEngineFilter } from "@/api/types";
import { QueryFreshness } from "@/components/Freshness";
import { Button, Card, ErrorNote, Segmented, Spinner } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { ENGINES, type Period, t, WarningBadges } from "../shared";
import { SITE_SECTIONS, type SiteSection } from "../tabs";
import { CompareSection } from "./CompareSection";
import { IndexSection } from "./IndexSection";
import { IssuesSection } from "./IssuesSection";
import { OpportunitiesSection } from "./OpportunitiesSection";
import { OverviewSection } from "./OverviewSection";
import { PagesSection } from "./PagesSection";
import { QueriesSection } from "./QueriesSection";
import { SegmentsSection } from "./SegmentsSection";
import { SiteHeader } from "./SiteHeader";
import { TimelineSection } from "./TimelineSection";

const st = tr.traffic.site;

/** Bu sitenin trafik verisini taşıyan sorgu anahtarları (["traffic", <tür>, projectId, …], GSC özet/fırsat/karşılaştırma). */
function siteKey(k: readonly unknown[], projectId: number): boolean {
  if (k[0] === "traffic") return k[2] === projectId;
  return (k[0] === "projectGsc" || k[0] === "gscOpportunities" || k[0] === "gscComparison") && k[1] === projectId;
}

export function SiteDetail({ projectId, days, engine, period, section, onSection, onBack }: {
  projectId: number;
  days: number;
  engine: TrafficEngineFilter;
  period: Period;
  section: SiteSection;
  onSection: (s: SiteSection) => void;
  onBack: () => void;
}) {
  const q = useTrafficSite(projectId, days, engine);
  if (q.isLoading) return <Spinner />;
  if (q.error || !q.data) {
    return (
      <div className="space-y-3">
        <Button variant="ghost" size="sm" icon={<ArrowLeft className="size-4" />} onClick={onBack}>{t.detail.back}</Button>
        <ErrorNote error={q.error} />
      </div>
    );
  }
  const d = q.data;
  if (d.empty) {
    return (
      <div className="trf-sd space-y-5">
        <SiteHeader d={d} onBack={onBack} />
        <Card><p className="text-sm text-muted">{t.detail.empty}</p></Card>
      </div>
    );
  }

  const engines = ENGINES.filter((e) => d.site_ids[e]);
  const multi = engines.length > 1;
  const options = Object.fromEntries(SITE_SECTIONS.map((s) => [s, st.sections[s]])) as Record<SiteSection, string>;

  return (
    <div className="trf-sd space-y-5">
      <SiteHeader d={d} onBack={onBack} />
      {d.summary.warnings.length > 0 && <WarningBadges warnings={d.summary.warnings} />}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="overflow-x-auto">
          <Segmented value={section} options={options} onChange={onSection} />
        </div>
        {/* Tek gösterge: açık bölümün (özet, fırsatlar, karşılaştırma…) bu siteye ait tüm sorguları. */}
        <QueryFreshness match={(k) => siteKey(k, projectId)} />
      </div>
      <div className="trf-sd-section space-y-5" key={section}>
      {section === "genel" && <OverviewSection d={d} projectId={projectId} days={days} engine={engine} />}
      {section === "karsilastirma" && <CompareSection projectId={projectId} d={d} days={days} engine={engine} period={period} multi={multi} />}
      {section === "sorgular" && <QueriesSection projectId={projectId} days={days} engine={engine} period={period} multi={multi} />}
      {section === "sayfalar" && <PagesSection projectId={projectId} days={days} engine={engine} multi={multi} />}
      {section === "segmentler" && <SegmentsSection projectId={projectId} days={days} engine={engine} />}
      {section === "sorunlu" && <IssuesSection projectId={projectId} days={days} engine={engine} />}
      {section === "olaylar" && <TimelineSection projectId={projectId} days={days} />}
      {section === "firsatlar" && <OpportunitiesSection projectId={projectId} days={days} />}
      {section === "dizin" && <IndexSection projectId={projectId} d={d} />}
      </div>
    </div>
  );
}
