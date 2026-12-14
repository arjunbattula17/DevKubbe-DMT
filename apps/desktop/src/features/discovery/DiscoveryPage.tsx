// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { CheckCircle2, GitBranch, Plus, Radar } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router";
import { actions, useAction, useDiscoveryResult } from "@/api/hooks";
import type { DiscoveryRepo } from "@/api/types";
import { Badge, Button, Card, EmptyState, ErrorNote, Input, Page, PageHeader, Progress, Table, Td } from "@/components/ui";
import { useAuth } from "@/features/auth/context";
import { DiscoveryRootsCard } from "@/features/system/SettingsPage";
import { tr } from "@/i18n/tr";

interface Row {
  key: string;
  selected: boolean;
  exists: boolean;
  name: string;
  slug: string;
  primary_domain: string;
  gsc_property: string;
  repo: DiscoveryRepo | null;
  server_ref: string;
  tags: string;
  confidence: string;
  notes: string[];
}

export function DiscoveryPage() {
  const auth = useAuth();
  const [jobId, setJobId] = useState<number | null>(null);
  const [rows, setRows] = useState<Row[]>([]);
  const { job, result } = useDiscoveryResult(jobId);
  const scan = useAction(() => actions.post<{ job_id: number }>("/api/discovery/scan"));
  const apply = useAction(
    (items: object[]) => actions.post<{ created: { id: number; name: string }[]; skipped: { name: string; reason: string }[] }>("/api/discovery/apply", { items }),
    [["projects"]],
  );

  useEffect(() => {
    if (!result) return;
    setRows(
      result.suggestions.map((s) => ({
        key: s.key, selected: s.selected, exists: s.exists, name: s.name, slug: s.slug, primary_domain: s.primary_domain,
        gsc_property: s.gsc_property, repo: s.repo, server_ref: "", tags: "seo", confidence: s.confidence, notes: s.notes_tr,
      })),
    );
  }, [result]);

  const running = job.data && ["queued", "running", "retrying"].includes(job.data.status);
  const update = (key: string, patch: Partial<Row>) => setRows((rs) => rs.map((r) => (r.key === key ? { ...r, ...patch } : r)));
  const addManual = (repo: DiscoveryRepo | null = null) =>
    setRows((rs) => [
      ...rs,
      {
        key: `manual-${Date.now()}`, selected: true, exists: false, name: repo?.folder ?? "", slug: "", primary_domain: "",
        gsc_property: "", repo, server_ref: "", tags: "", confidence: "manual", notes: [],
      },
    ]);
  const selected = rows.filter((r) => r.selected && !r.exists);
  const c = tr.discovery.columns;

  return (
    <Page>
      <PageHeader
        title={tr.discovery.title}
        subtitle={tr.discovery.intro}
        actions={
          <Button
            variant="primary"
            icon={<Radar className="size-4" />}
            busy={scan.isPending || Boolean(running)}
            disabled={auth.server}
            onClick={() => scan.mutate(undefined, { onSuccess: (r) => setJobId(r.job_id) })}
          >
            {result ? tr.discovery.rescan : tr.discovery.scan}
          </Button>
        }
      />
      <ErrorNote error={scan.error} />
      {auth.server && (
        <div className="rounded-lg border border-info/30 bg-info-soft px-3 py-2 text-sm text-info">{tr.discovery.serverNotice}</div>
      )}

      {running && job.data && (
        <Card>
          <div className="space-y-2">
            <div className="text-sm">{job.data.progress_text ?? tr.discovery.scanning}</div>
            <Progress value={job.data.progress} />
          </div>
        </Card>
      )}
      {job.data?.status === "failed" && <ErrorNote error={new Error(job.data.error ?? tr.errors.generic)} />}

      {!running && rows.length === 0 && !(result && result.unmatched_repos.length > 0) && (
        <Card>
          <EmptyState
            icon={<Radar className="size-8" />}
            title={result ? tr.discovery.noSuggestions : tr.discovery.notScanned}
            hint={result ? tr.discovery.noSuggestionsHint : tr.discovery.notScannedHint}
            action={result && <Button icon={<Plus className="size-4" />} onClick={() => addManual()}>{tr.discovery.manual}</Button>}
          />
        </Card>
      )}

      {rows.length > 0 && (
        <Card
          title={tr.discovery.suggestions}
          actions={
            <>
              <Button icon={<Plus className="size-4" />} onClick={() => addManual()}>
                {tr.discovery.manual}
              </Button>
              <Button variant="primary" disabled={selected.length === 0} busy={apply.isPending} onClick={() => apply.mutate(
                selected.map((r) => ({
                  name: r.name, slug: r.slug || undefined, primary_domain: r.primary_domain || undefined,
                  gsc_property: r.gsc_property || undefined, server_ref: r.server_ref || undefined,
                  tags: r.tags.split(",").map((t) => t.trim()).filter(Boolean),
                  repo: r.repo ? { path: r.repo.path, remote_name: r.repo.remote_name, remote_url: r.repo.remote_url, default_branch: r.repo.default_branch } : undefined,
                })),
              )}>
                {tr.discovery.apply(selected.length)}
              </Button>
            </>
          }
        >
          <p className="mb-3 text-xs text-muted">{tr.discovery.manualHint}</p>
          <Table head={[c.select, c.name, c.slug, c.domain, c.gsc, c.repo, c.server, c.tags, c.match]}>
            {rows.map((r) => (
              <tr key={r.key} className={r.exists ? "opacity-60" : undefined}>
                <Td>
                  <input type="checkbox" disabled={r.exists} checked={r.selected && !r.exists} onChange={(e) => update(r.key, { selected: e.target.checked })} />
                </Td>
                <Td><Input className="h-8 min-w-36" value={r.name} onChange={(e) => update(r.key, { name: e.target.value })} /></Td>
                <Td><Input className="h-8 min-w-28 font-mono text-xs" value={r.slug} onChange={(e) => update(r.key, { slug: e.target.value })} /></Td>
                <Td><Input className="h-8 min-w-44 font-mono text-xs" value={r.primary_domain} onChange={(e) => update(r.key, { primary_domain: e.target.value })} /></Td>
                <Td className="font-mono text-xs">{r.gsc_property || tr.common.dash}</Td>
                <Td>
                  {r.repo ? (
                    <div className="space-y-0.5">
                      <div className="flex items-center gap-1 font-mono text-xs"><GitBranch className="size-3.5 text-muted" />{r.repo.folder}</div>
                      <div className="text-caption text-muted">{tr.discovery.repoState(r.repo.default_branch ?? tr.common.dash, r.repo.dirty, r.repo.behind)}</div>
                    </div>
                  ) : (
                    <Badge>{tr.projects.noRepo}</Badge>
                  )}
                </Td>
                <Td><Input className="h-8 min-w-28 font-mono text-xs" value={r.server_ref} onChange={(e) => update(r.key, { server_ref: e.target.value })} /></Td>
                <Td><Input className="h-8 min-w-28" value={r.tags} onChange={(e) => update(r.key, { tags: e.target.value })} /></Td>
                <Td>
                  {r.exists ? (
                    <Badge tone="neutral">{tr.discovery.exists}</Badge>
                  ) : (
                    <Badge tone={r.confidence === "yuksek" ? "ok" : r.confidence === "orta" ? "info" : "neutral"}>
                      {tr.discovery.confidence[r.confidence] ?? tr.discovery.manual}
                    </Badge>
                  )}
                  {r.notes.map((n) => <p key={n} className="mt-1 max-w-56 text-caption text-muted">{n}</p>)}
                </Td>
              </tr>
            ))}
          </Table>
          <div className="mt-3"><ErrorNote error={apply.error} /></div>
          {apply.data && (
            <div className="mt-3 flex flex-wrap items-center gap-3 rounded-lg bg-ok-soft px-3 py-2 text-sm text-ok">
              <CheckCircle2 className="size-4" />
              {tr.discovery.applied(apply.data.created.length)}
              {apply.data.skipped.length > 0 && <span className="text-warn">{tr.discovery.skipped(apply.data.skipped.length)}</span>}
              <Link to="/projeler" className="ml-auto underline">{tr.discovery.goProjects}</Link>
            </div>
          )}
        </Card>
      )}

      {result && result.unmatched_repos.length > 0 && (
        <Card title={tr.discovery.unmatched}>
          <p className="mb-3 text-xs text-muted">{tr.discovery.unmatchedHint}</p>
          <ul className="divide-y divide-line">
            {result.unmatched_repos.map((repo) => (
              <li key={repo.path} className="flex items-center justify-between gap-3 py-2">
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5 font-mono text-sm"><GitBranch className="size-4 text-muted" />{repo.folder}</div>
                  <div className="text-xs text-muted">{[repo.stack, repo.top_hosts.slice(0, 3).map(([h]) => h).join(", ")].filter(Boolean).join(" · ")}</div>
                </div>
                <Button size="sm" onClick={() => addManual(repo)}>{tr.discovery.addUnmatched}</Button>
              </li>
            ))}
          </ul>
        </Card>
      )}
      <DiscoveryRootsCard />
    </Page>
  );
}
