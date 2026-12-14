// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { Archive, ArchiveRestore, GitBranch, Globe, Plus, Trash2 } from "lucide-react";
import { Fragment, useEffect, useState } from "react";
import { useParams } from "react-router";
import { actions, useAction, useProject } from "@/api/hooks";
import type { ProjectDetail } from "@/api/types";
import { ProjectStatusBadge } from "@/components/status";
import { HudFlow } from "@/components/HudSignals";
import { Badge, Button, Card, ErrorNote, Field, Input, Page, PageHeader, Select, Spinner, Tabs, Textarea } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { useTabParam } from "@/lib/useTabParam";
import { ChangesList, RunsCard } from "@/features/crawl/ChangesList";
import { CrawlCard } from "@/features/crawl/CrawlCard";
import { PagesTab } from "@/features/crawl/PagesTab";
import { SitemapTab } from "@/features/crawl/SitemapTab";
import { AppStoreTab } from "@/features/appstore/AppStoreTab";
import { GeoTab } from "@/features/geo/GeoTab";
import { ImagesTab } from "@/features/images/ImagesTab";
import { FindingsView } from "@/features/findings/FindingsPage";
import { ImpactTab } from "@/features/impact/ImpactTab";
import { IndexingProjectPanel } from "@/features/indexing/IndexingProjectPanel";
import { PerformanceTab } from "@/features/performance/PerformanceTab";
import { ReportButton } from "@/features/reports/ReportButton";
import { SecurityTab } from "@/features/security/SecurityTab";
import { ProjectSeoWorksCard } from "@/features/seowork/ProjectSeoWorksCard";
import { TasksView } from "@/features/tasks/TaskCenterPage";
import { ActivityFeed } from "@/features/team/TeamPage";
import { useCan } from "@/features/auth/context";
import { UiTestsTab } from "@/features/uitest/UiTestsTab";
import { GscLegacyPanel } from "./GscLegacyPanel";
import { AppliedStrategiesCard, PageTypesCard } from "./PageTypesCard";
import { ClaudeTab, ReadinessCard, SeoTab } from "./ProjectRuleTabs";

type TabKey = keyof typeof tr.projectDetail.tabs;
const TAB_KEYS = Object.keys(tr.projectDetail.tabs) as TabKey[];

function Overview({ p, onEditConnections }: { p: ProjectDetail; onEditConnections?: () => void }) {
  const [host, setHost] = useState("");
  const add = useAction(() => actions.post(`/api/projects/${p.id}/hosts`, { host, role: "alias" }), [["project", String(p.id)], ["project"]]);
  const remove = useAction((hostId: number) => actions.del(`/api/projects/${p.id}/hosts/${hostId}`), [["project"]]);
  // Alan adı ekleme/kaldırma sunucuda yalnız yöneticiye açık (server_guard): diğer roller yalnız listeyi görür.
  const can = useCan();
  const pd = tr.projectDetail;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <ReadinessCard projectId={p.id} className="lg:col-span-2" />
      <CrawlCard p={p} />
      <Card title={pd.hosts}>
        <ul className="space-y-1.5">
          {p.hosts.map((h) => (
            <li key={h.id} className="flex items-center justify-between gap-2 text-sm">
              <span className="flex items-center gap-1.5 font-mono text-xs">
                <Globe className="size-3.5 text-muted" />
                {h.host}
              </span>
              <span className="flex items-center gap-1">
                <Badge tone={h.role === "primary" ? "accent" : "neutral"}>{pd.role[h.role]}</Badge>
                {can.admin && h.role !== "primary" && (
                  <Button size="sm" variant="ghost" aria-label={tr.common.remove} onClick={() => remove.mutate(h.id)}>
                    <Trash2 className="size-3.5" />
                  </Button>
                )}
              </span>
            </li>
          ))}
        </ul>
        {can.admin && (
          <div className="mt-3 flex gap-2">
            <Input value={host} onChange={(e) => setHost(e.target.value)} placeholder={pd.hostPlaceholder} aria-label={pd.hostPlaceholder} />
            <Button icon={<Plus className="size-4" />} disabled={!host.trim()} busy={add.isPending} onClick={() => add.mutate(undefined, { onSuccess: () => setHost("") })}>
              {tr.common.add}
            </Button>
          </div>
        )}
        <div className="mt-2">
          <ErrorNote error={add.error ?? remove.error} />
        </div>
      </Card>
      <AppliedStrategiesCard projectId={p.id} />
      <ProjectSeoWorksCard projectId={p.id} />
      <Card
        title={pd.connections}
        className="lg:col-span-2"
        actions={onEditConnections && <Button size="sm" variant="ghost" onClick={onEditConnections}>{pd.editConnections}</Button>}
      >
        {p.connections.length === 0 ? (
          <p className="text-sm text-muted">{tr.common.none}</p>
        ) : (
          <ul className="divide-y divide-line">
            {p.connections.map((c) => (
              <li key={c.id} className="py-2.5">
                <div className="flex items-center gap-1.5 text-sm font-medium">
                  {c.kind === "repo" ? <GitBranch className="size-4 text-muted" /> : <Globe className="size-4 text-muted" />}
                  {pd.connectionKind[c.kind] ?? c.kind}
                </div>
                <dl className="mt-1 grid grid-cols-[9rem_1fr] gap-x-3 gap-y-0.5 text-xs">
                  {Object.entries(c.config)
                    .filter(([, v]) => v)
                    .map(([k, v]) => (
                      <Fragment key={k}>
                        <dt className="text-muted">{pd.connectionFields[k] ?? k}</dt>
                        <dd className="min-w-0 font-mono [overflow-wrap:anywhere]">{String(v)}</dd>
                      </Fragment>
                    ))}
                </dl>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

function SettingsTab({ p }: { p: ProjectDetail }) {
  const gscConn = p.connections.find((c) => c.kind === "gsc");
  const repoConn = p.connections.find((c) => c.kind === "repo");
  const [f, setF] = useState({
    name: p.name, domain: p.primary_domain ?? "", server: p.server_ref ?? "", description: p.description ?? "",
    notes: p.notes ?? "", tags: p.tags.join(", "), gsc: gscConn?.config.property ?? "", repo: repoConn?.config.path ?? "",
    status: p.status,
  });
  useEffect(() => {
    setF((prev) => ({ ...prev, status: p.status }));
  }, [p.status]);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const save = useAction(
    async () => {
      await actions.patch(`/api/projects/${p.id}`, {
        name: f.name, primary_domain: f.domain || undefined, server_ref: f.server || null, description: f.description || null,
        notes: f.notes || null, tags: f.tags.split(",").map((t) => t.trim()).filter(Boolean), status: f.status,
      });
      if (f.gsc.trim() && f.gsc.trim() !== (gscConn?.config.property ?? ""))
        await actions.put(`/api/projects/${p.id}/connections`, { kind: "gsc", config: { property: f.gsc.trim() } });
      if (f.repo.trim() && f.repo.trim() !== (repoConn?.config.path ?? ""))
        await actions.put(`/api/projects/${p.id}/connections`, { kind: "repo", config: { ...repoConn?.config, path: f.repo.trim() } });
    },
    [["project"], ["projects"]],
  );
  const archive = useAction((status: string) => actions.patch(`/api/projects/${p.id}`, { status }), [["project"], ["projects"]]);
  const pf = tr.projects.form;
  return (
    <div className="space-y-4">
      <Card title={tr.projectDetail.tabs.settings}>
        <div className="grid gap-4 md:grid-cols-2">
          <Field label={pf.name}><Input value={f.name} onChange={set("name")} /></Field>
          <Field label={pf.domain} hint={pf.domainHint}><Input value={f.domain} onChange={set("domain")} /></Field>
          <Field label={pf.gsc} hint={pf.gscHint}><Input value={f.gsc} onChange={set("gsc")} /></Field>
          <Field label={pf.repo} hint={pf.repoHint}><Input value={f.repo} onChange={set("repo")} /></Field>
          <Field label={pf.server} hint={pf.serverHint}><Input value={f.server} onChange={set("server")} /></Field>
          <Field label={pf.status}>
            <Select value={f.status} onChange={set("status")}>
              {Object.entries(tr.status.project).map(([k, v]) => (
                <option key={k} value={k}>{v}</option>
              ))}
            </Select>
          </Field>
          {/* Etiketler tam genişlikte: açıklama ve notlar aynı satırda yan yana kalır. */}
          <div className="md:col-span-2">
            <Field label={pf.tags} hint={pf.tagsHint}><Input value={f.tags} onChange={set("tags")} /></Field>
          </div>
          <Field label={pf.description}><Textarea value={f.description} onChange={set("description")} /></Field>
          <Field label={pf.notes}><Textarea value={f.notes} onChange={set("notes")} /></Field>
        </div>
        <div className="mt-4 flex items-center gap-3">
          <Button variant="primary" busy={save.isPending} onClick={() => save.mutate(undefined)}>{tr.common.save}</Button>
          {save.isSuccess && <span className="text-sm text-ok">{tr.common.saved}</span>}
        </div>
        <div className="mt-3"><ErrorNote error={save.error} /></div>
      </Card>
      <PageTypesCard projectId={p.id} />
      <Card title={tr.projectDetail.archiveTitle}>
        <div className="flex items-start justify-between gap-4">
          <p className="text-sm text-muted">{tr.projectDetail.archiveHint}</p>
          {p.status === "archived" ? (
            <Button icon={<ArchiveRestore className="size-4" />} busy={archive.isPending} onClick={() => archive.mutate("active")}>
              {tr.projectDetail.unarchive}
            </Button>
          ) : (
            <Button variant="danger" icon={<Archive className="size-4" />} busy={archive.isPending} onClick={() => archive.mutate("archived")}>
              {tr.projectDetail.archive}
            </Button>
          )}
        </div>
      </Card>
    </div>
  );
}

function LogsTab({ p }: { p: ProjectDetail }) {
  return <ActivityFeed projectId={p.id} title={tr.projectDetail.logsTitle} defaultSystem />;
}

export function ProjectDetailPage() {
  const id = Number(useParams().id);
  const project = useProject(id);
  const can = useCan();
  // Proje ayarları yalnız yöneticide değişir (sunucu da reddeder); diğer rollere sekme gösterilmez.
  const tabKeys = can.admin ? TAB_KEYS : TAB_KEYS.filter((k) => k !== "settings");
  const [tab, setTab] = useTabParam<TabKey>(tabKeys, "overview");
  if (project.isLoading) return <Spinner />;
  if (project.error || !project.data) return <ErrorNote error={project.error} />;
  const p = project.data;

  return (
    <Page>
      <PageHeader
        title={
          <span className="flex items-center gap-3">
            {p.name}
            <ProjectStatusBadge status={p.status} />
          </span>
        }
        subtitle={[p.primary_domain, p.server_ref].filter(Boolean).join(" · ") || undefined}
        actions={
          <div className="flex items-center gap-2">
            {p.tags.map((t) => <Badge key={t} tone="accent">{t}</Badge>)}
            <ReportButton projectId={p.id} />
          </div>
        }
      />
      {(() => {
        const on = [Boolean(p.primary_domain), Boolean(p.local_repo_path || p.repo_path), Boolean(p.gsc_property || p.gsc_matched), Boolean(p.server_ref)];
        const names = tr.hud.signals.projectNodes.filter((_, i) => on[i]);
        return <HudFlow label={tr.hud.signals.projectLabel} nodes={tr.hud.signals.projectNodes} links={["off", "off", "off"]} on={on} title={tr.hud.signals.projectTitle(names)} />;
      })()}
      <Tabs items={tabKeys.map((key) => ({ key, label: tr.projectDetail.tabs[key] }))} value={tab} onChange={setTab} />
      {tab === "overview" && <Overview p={p} onEditConnections={can.admin ? () => setTab("settings") : undefined} />}
      {tab === "pages" && <PagesTab projectId={p.id} projectName={p.name} />}
      {tab === "blogs" && <PagesTab projectId={p.id} projectName={p.name} fixedType="blog_article" />}
      {tab === "sitemap" && <SitemapTab projectId={p.id} />}
      {tab === "indexing" && <IndexingProjectPanel projectId={p.id} />}
      {tab === "images" && <ImagesTab projectId={p.id} />}
      {tab === "performance" && <PerformanceTab projectId={p.id} />}
      {tab === "ui" && <UiTestsTab projectId={p.id} />}
      {tab === "security" && <SecurityTab projectId={p.id} />}
      {tab === "appstore" && <AppStoreTab projectId={p.id} />}
      {tab === "geo" && <GeoTab projectId={p.id} />}
      {tab === "impact" && <ImpactTab projectId={p.id} />}
      {tab === "changes" && (
        <div className="space-y-4">
          <ChangesList projectId={p.id} />
          <RunsCard projectId={p.id} />
        </div>
      )}
      {tab === "gsc" && <GscLegacyPanel projectId={p.id} />}
      {tab === "seo" && <SeoTab projectId={p.id} onOpenFindings={() => setTab("findings")} />}
      {tab === "findings" && <FindingsView fixedProjectId={p.id} />}
      {tab === "tasks" && <TasksView fixedProjectId={p.id} />}
      {tab === "claude" && <ClaudeTab projectId={p.id} />}
      {tab === "logs" && <LogsTab p={p} />}
      {tab === "settings" && <SettingsTab p={p} />}
    </Page>
  );
}
