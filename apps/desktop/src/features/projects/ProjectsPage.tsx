// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { Folder, FolderKanban, GitBranch, Plus, Wand2 } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { useProjects } from "@/api/hooks";
import { ProjectStatusBadge } from "@/components/status";
import { Badge, Button, EmptyState, ErrorNote, Page, PageHeader, RowOpen, Spinner, Table, Td } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { HudMeter } from "@/components/HudSignals";
import { tr } from "@/i18n/tr";
import { NewProjectDialog } from "./ProjectForm";

export function ProjectsPage() {
  const [archived, setArchived] = useState(false);
  const [open, setOpen] = useState(false);
  const projects = useProjects(archived);
  const navigate = useNavigate();
  const c = tr.projects.columns;
  const can = useCan();

  return (
    <Page>
      <PageHeader
        title={tr.projects.title}
        subtitle={tr.projects.subtitle}
        actions={
          <>
            <label className="flex items-center gap-2 text-sm text-muted">
              <input type="checkbox" checked={archived} onChange={(e) => setArchived(e.target.checked)} />
              {tr.projects.showArchived}
            </label>
            {can.admin && (
              <>
                <Link to="/projeler/kesif">
                  <Button icon={<Wand2 className="size-4" />}>{tr.projects.discovery}</Button>
                </Link>
                <Button variant="primary" icon={<Plus className="size-4" />} onClick={() => setOpen(true)}>
                  {tr.projects.add}
                </Button>
              </>
            )}
          </>
        }
      />
      {projects.error ? (
        <ErrorNote error={projects.error} />
      ) : !projects.data ? (
        <Spinner />
      ) : (
        <>
        {projects.data.length > 0 && (
          <HudMeter label={tr.hud.signals.meter.projects} parts={(["active", "paused", "archived"] as const).map((st) => ({
            key: st,
            label: tr.status.project[st] ?? st,
            value: projects.data.filter((p) => p.status === st).length,
            tone: st === "active" ? "teal" : st === "paused" ? "amber" : "dim",
          }))} />
        )}
        <Table
          head={[c.name, c.domain, c.gsc, c.repo, c.tags, c.status]}
          empty={(projects.data ?? []).length === 0 && <EmptyState icon={<FolderKanban className="size-8" />} title={tr.projects.empty} />}
        >
          {(projects.data ?? []).map((p) => (
            <tr key={p.id} className="cursor-pointer hover:bg-panel-2" onClick={() => navigate(`/projeler/${p.id}`)}>
              <Td className="font-medium"><RowOpen onOpen={() => navigate(`/projeler/${p.id}`)}>{p.name}</RowOpen></Td>
              <Td className="text-muted">{p.primary_domain ?? tr.common.dash}</Td>
              <Td>
                {p.gsc_property ? <span className="font-mono text-xs">{p.gsc_property}</span>
                  : p.gsc_matched ? <span className="font-mono text-xs text-muted" title={tr.projects.gscMatchedHint}>{p.gsc_matched}</span>
                  : <span className="text-muted">{tr.common.dash}</span>}
              </Td>
              <Td>
                {p.repo_path ? (
                  <span className="flex items-center gap-1 font-mono text-xs">
                    <GitBranch className="size-3.5 text-muted" />
                    {p.repo_path}
                  </span>
                ) : p.local_repo_path ? (
                  <span className="flex items-center gap-1 font-mono text-xs" title={tr.projects.releaseFolderHint}>
                    <Folder className="size-3.5 text-muted" />
                    {p.local_repo_path}
                  </span>
                ) : (
                  <Badge>{tr.projects.noRepo}</Badge>
                )}
              </Td>
              <Td>
                {p.tags.length > 0 ? (
                  <div className="flex flex-wrap gap-1">
                    {p.tags.map((t) => (
                      <Badge key={t} tone="accent">
                        {t}
                      </Badge>
                    ))}
                  </div>
                ) : (
                  <span className="text-muted">{tr.common.dash}</span>
                )}
              </Td>
              <Td>
                <ProjectStatusBadge status={p.status} />
              </Td>
            </tr>
          ))}
        </Table>
        </>
      )}
      <NewProjectDialog open={open} onClose={() => setOpen(false)} onCreated={(p) => navigate(`/projeler/${p.id}`)} />
    </Page>
  );
}
