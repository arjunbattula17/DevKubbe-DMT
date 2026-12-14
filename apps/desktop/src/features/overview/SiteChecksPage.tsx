// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Site Kontrolleri: Güvenlik, Performans, GEO ve UI Testleri tek çatı altında. Üstte her alanın kartı (kaç projede
 * sorun var, kaçı taranmadı, son tarama); kart ya da sekme seçilince o alanın proje tablosu açılır. Eski adresler
 * (/guvenlik, /performans, /geo, /ui-testleri) buraya yönlenir. */
import type { ReactNode } from "react";
import { useOverview } from "@/api/hooks";
import type { OverviewArea, OverviewRows } from "@/api/types";
import { Page, PageHeader, Tabs } from "@/components/ui";
import { HudRadar } from "@/components/HudSignals";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { once, tarihSaat } from "@/lib/format";
import { useTabParam } from "@/lib/useTabParam";
import { CHECK_TABS, type CheckRowsByTab, type CheckSummary, type CheckTab, geoSummary, performanceSummary, securitySummary, uiTestSummary } from "./checks";
import { ChecksMatrix } from "./ChecksMatrix";
import { GeoOverviewPage, PerformanceOverviewPage, SecurityOverviewPage, UiTestsOverviewPage } from "./OverviewPages";
import "./checks-hud.css";

const c = tr.checks;

const AREA: Record<CheckTab, OverviewArea> = { guvenlik: "security", performans: "performance", geo: "geo", ui: "uitest" };

function useSummary(tab: CheckTab): { summary?: CheckSummary; off: boolean; failed: boolean } {
  const q = useOverview(AREA[tab]);
  const data = q.data;
  if (!data) return { off: false, failed: Boolean(q.error) };
  const rows = data.rows as OverviewRows[OverviewArea][];
  const summary =
    tab === "guvenlik" ? securitySummary(rows as OverviewRows["security"][])
    : tab === "performans" ? performanceSummary(rows as OverviewRows["performance"][])
    : tab === "geo" ? geoSummary(rows as OverviewRows["geo"][])
    : uiTestSummary(rows as OverviewRows["uitest"][]);
  return { summary, off: !data.engine_enabled, failed: false };
}

function SummaryCard({ tab, active, onSelect }: { tab: CheckTab; active: boolean; onSelect: () => void }) {
  const { summary, off, failed } = useSummary(tab);
  let value: ReactNode;
  let tone: "bad" | "ok" | "muted" = "muted";
  let hint: ReactNode = null;
  if (!summary) {
    value = failed ? tr.common.dash : <span className="inline-block h-6 w-28 animate-pulse rounded bg-panel-2 align-middle" />;
  } else if (off && summary.scanned === 0) {
    value = c.engineOff;
  } else if (summary.projects === 0) {
    value = c.noProjects;
  } else if (summary.scanned === 0) {
    value = c.notScanned;
  } else if (summary.withIssues > 0) {
    value = c.withIssues(summary.withIssues);
    tone = "bad";
  } else {
    value = c.clean;
    tone = "ok";
  }
  if (summary && summary.scanned > 0) {
    const unscanned = summary.projects - summary.scanned;
    hint = (
      <>
        {summary.last && <span title={tarihSaat(summary.last)}>{c.lastRun(once(summary.last))}</span>}
        {unscanned > 0 && <span className="text-warn">{c.unscanned(unscanned)}</span>}
      </>
    );
  }
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-pressed={active}
      data-tone={tone === "bad" ? "bad" : tone === "ok" ? undefined : "idle"}
      className={cn(
        "chk-card ui-stat ui-stat-btn rounded-xl border bg-panel p-4 text-left shadow-sm transition-colors hover:bg-panel-2/60",
        active ? "border-accent ring-1 ring-accent" : "border-line",
      )}
    >
      <span className="flex items-center justify-between gap-2">
        <span className="text-ui text-muted">{c.tabs[tab]}</span>
        {summary && (() => {
          const st = tone === "bad" ? "issues" : tone === "ok" ? "clean" : "idle";
          return <HudRadar state={st} title={tr.hud.signals.radar[st]} />;
        })()}
      </span>
      <div className={cn("mt-1.5 text-lg font-semibold", tone === "bad" && "text-bad", tone === "ok" && "text-ok", tone === "muted" && "text-muted")}>
        {value}
      </div>
      <div className="mt-1 flex min-h-4 flex-wrap gap-x-3 text-xs text-muted">{hint}</div>
      {/* Kapsam şeridi: sorunlu / sorunsuz / taranmamış proje payı (sayılar zaten yukarıda; yalnız görsel). */}
      <span className="chk-card-bar" aria-hidden>
        {summary && summary.projects > 0 && (
          <>
            <i data-s="issue" style={{ flexGrow: summary.withIssues }} />
            <i data-s="clean" style={{ flexGrow: summary.scanned - summary.withIssues }} />
            <i data-s="unscanned" style={{ flexGrow: summary.projects - summary.scanned }} />
          </>
        )}
      </span>
    </button>
  );
}

/** Matris dört alanın satırlarını aynı sorgulardan alır (kartlarla ortak önbellek; ek istek yok). */
function useMatrixData(): CheckRowsByTab {
  const sec = useOverview("security").data;
  const perf = useOverview("performance").data;
  const geo = useOverview("geo").data;
  const ui = useOverview("uitest").data;
  return { guvenlik: sec?.rows, performans: perf?.rows, geo: geo?.rows, ui: ui?.rows };
}

export function SiteChecksPage() {
  const [tab, setTab] = useTabParam(CHECK_TABS, "guvenlik");
  const matrix = useMatrixData();
  return (
    <Page>
      <PageHeader title={c.title} subtitle={c.subtitle} />
      <div className="chk-cards grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {CHECK_TABS.map((t) => <SummaryCard key={t} tab={t} active={t === tab} onSelect={() => setTab(t)} />)}
      </div>
      <ChecksMatrix data={matrix} tab={tab} onSelect={setTab} />
      <Tabs items={CHECK_TABS.map((key) => ({ key, label: c.tabs[key] }))} value={tab} onChange={setTab} />
      <div className="chk-detail" key={tab}>
      {tab === "guvenlik" && <SecurityOverviewPage embedded />}
      {tab === "performans" && <PerformanceOverviewPage embedded />}
      {tab === "geo" && <GeoOverviewPage embedded />}
      {tab === "ui" && <UiTestsOverviewPage embedded />}
      </div>
    </Page>
  );
}
