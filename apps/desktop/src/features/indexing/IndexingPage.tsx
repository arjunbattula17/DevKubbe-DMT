// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** İndeksleme & Sitemap (Faz 19c; Faz 64'te kullanıcının sorularına göre yeniden düzenlendi). Üstte site seçici ve
 * yalnız bir bağlantı çalışmıyorsa tek satırlık uyarı; dört sekme: Dizin Durumu (sayfalar dizinde mi, neden değil),
 * Dizine Ekleme (Google'a bugün ne gitti, sırada ne var), Sitemap'ler (sorun var mı), Bağlantılar (çalışıyor mu).
 * Site seçilince Dizin Durumu ve Sitemap'ler o sitenin ayrıntısını gösterir; geniş ekranda sağda Etkinlik paneli. */
import { AlertTriangle } from "lucide-react";
import { useEffect } from "react";
import { useSearchParams } from "react-router";
import { useIndexBatches, useIndexingStatus, useProjects, useSitemapOverview } from "@/api/hooks";
import { QueryFreshness } from "@/components/Freshness";
import { Badge, Button, ErrorNote, Page, PageHeader, Select, Tabs } from "@/components/ui";
import { HudMeter } from "@/components/HudSignals";
import { tr } from "@/i18n/tr";
import { ActivityPanel, ActivityProvider } from "./activity";
import { ConnectionsTab, connectionProblems } from "./ConnectionsTab";
import { IndexTab } from "./IndexTab";
import { ListSkeleton, StatSkeleton } from "./parts";
import { RequestsTab } from "./RequestsTab";
import { SitemapsTab } from "./SitemapsTab";
import { INDEXING_TABS as TABS, type IndexingTab as Tab, resolveIndexingTab, sitemapsRead } from "./tabs";
import "./indexing-hud.css";

const t = tr.indexing;
const p = t.page;

/** Bir bağlantı çalışmıyorsa her sekmede görünen tek satır; Bağlantılar sekmesinde gösterilmez (orada ayrıntısı var). */
function ProblemBanner({ problems, onFix }: { problems: string[]; onFix: () => void }) {
  if (!problems.length) return null;
  return (
    <div role="status" data-testid="connection-banner"
      className="idx-banner flex flex-wrap items-center gap-x-3 gap-y-2 rounded-xl border border-warn/40 bg-warn-soft px-4 py-2.5 text-sm">
      <AlertTriangle className="size-4 shrink-0 text-warn" />
      <span className="font-medium">{p.problemTitle}</span>
      <span className="min-w-0 flex-1">{problems.join(" · ")}</span>
      <Button size="sm" onClick={onFix}>{p.problemFix}</Button>
    </div>
  );
}

function Body() {
  const [params, setParams] = useSearchParams();
  const projects = useProjects();
  const status = useIndexingStatus();
  const batches = useIndexBatches();
  const sitemaps = useSitemapOverview();
  const { tab, legacy } = resolveIndexingTab(params.get("tab"));
  const projectId = Number(params.get("site")) || null;
  const list = projects.data ?? [];
  const project = list.find((x) => x.id === projectId);
  const name = project?.name ?? tr.common.dash;
  const set = (next: { tab?: Tab; site?: number | null }) => {
    const n = new URLSearchParams(params);
    if (next.tab) n.set("tab", next.tab);
    if (next.site !== undefined) {
      if (next.site) n.set("site", String(next.site));
      else n.delete("site");
    }
    setParams(n, { replace: true });
  };
  // Eski sekme adresi (?tab=overview|inspection|history) yeni adına çevrilir; menüde doğru alt öğe seçili görünür.
  useEffect(() => {
    if (!legacy) return;
    const n = new URLSearchParams(params);
    n.set("tab", tab);
    setParams(n, { replace: true });
  }, [legacy, tab, params, setParams]);

  const st = status.data;
  const problems = connectionProblems(st);
  const waiting = (batches.data ?? []).filter((b) => b.status === "pending_approval" && (!projectId || b.project_id === projectId)).length;
  const smRows = (sitemaps.data?.projects ?? []).filter((x) => !projectId || x.project_id === projectId);
  // Site haritası hiç okunmamış projede "acil iş" ölçülmüş bir sorun değildir: sayılmaz, hiç ölçüm yoksa "—" yazılır.
  const measured = smRows.filter(sitemapsRead);
  const urgent = measured.reduce((n, x) => n + x.actions.critical + x.actions.high, 0);
  const critical = measured.some((x) => x.actions.critical > 0);

  return (
    <Page width="wide" className="idx-page">
      <PageHeader title={t.title} subtitle={t.subtitle} actions={<>
        <QueryFreshness queryKeys={[["indexing"], ["indexActivity"], ["gscQuota"], ["gscSitemapSubmissions"]]} />
        <label className="flex items-center gap-2 text-sm">
          <span className="text-muted">{p.site}</span>
          <Select aria-label={p.site} value={projectId ?? ""} className="min-w-56"
            onChange={(e) => set({ site: e.target.value ? Number(e.target.value) : null })}>
            <option value="">{p.allSites}</option>
            {list.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </Select>
        </label>
      </>} />
      <ErrorNote error={status.error ?? projects.error} />
      {tab !== "connections" && <ProblemBanner problems={problems} onFix={() => set({ tab: "connections" })} />}
      {st && batches.data && sitemaps.data && (
        <HudMeter label={tr.hud.signals.indexingLabel} parts={[
          { key: "waiting", label: tr.hud.signals.indexingParts.waiting, value: waiting, tone: "amber" },
          { key: "urgent", label: tr.hud.signals.indexingParts.urgent, value: measured.length > 0 || smRows.length === 0 ? urgent : null, tone: critical ? "red" : "amber" },
          { key: "problems", label: tr.hud.signals.indexingParts.problems, value: problems.length, tone: "red" },
        ]} />
      )}
      {/* Etkinlik paneli yalnız çok geniş ekranda yanda durur; daha darda geniş tablolar sıkışmasın diye alta iner. */}
      <div className="grid gap-5 2xl:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="min-w-0 space-y-5">
          <Tabs
            items={TABS.map((key) => ({
              key,
              label: p.tabs[key],
              badge:
                key === "requests" && waiting > 0 ? <Badge tone="warn">{waiting}</Badge>
                : key === "sitemaps" && urgent > 0 ? <Badge tone={critical ? "bad" : "warn"}>{urgent}</Badge>
                : key === "connections" && problems.length > 0 ? <Badge tone="bad">{problems.length}</Badge>
                : undefined,
            }))}
            value={tab}
            onChange={(key) => set({ tab: key })}
          />
          {tab === "index" && <IndexTab projectId={projectId} projectName={name} onSite={(id) => set({ site: id })} />}
          {tab === "requests" && <RequestsTab projectId={projectId} projectName={name} hasProperty={Boolean(project?.gsc_property || project?.gsc_matched)} />}
          {tab === "sitemaps" && <SitemapsTab projectId={projectId} projectName={name} onSite={(id) => set({ site: id })} />}
          {tab === "connections" && (st ? <ConnectionsTab st={st} projectId={projectId} /> : (
            <div className="space-y-5">
              <StatSkeleton />
              <ListSkeleton rows={6} />
            </div>
          ))}
        </div>
        <aside className="min-w-0">
          <ActivityPanel projectId={projectId} className="2xl:sticky 2xl:top-4 2xl:max-h-[calc(100vh-2rem)] 2xl:overflow-auto" />
        </aside>
      </div>
    </Page>
  );
}

export function IndexingPage() {
  return (
    <ActivityProvider>
      <Body />
    </ActivityProvider>
  );
}
