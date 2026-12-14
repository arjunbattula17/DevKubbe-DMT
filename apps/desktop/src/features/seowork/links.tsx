// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** SEO Çalışmaları — yayın yerleri (Faz 56b): çalışmanın yapıldığı dış sayfalar. Hücre penceresinde projenin
 * listesi, çalışma ayrıntısında sitelere göre özet ve tüm bağlantılar; ekleme/düzenleme ve takip.csv içe aktarma.
 * Kayıt silinmez: kalkan bağlantı "Kaldırıldı" yapılır. */
import { ExternalLink, FileUp, Link2, Plus } from "lucide-react";
import { useMemo, useState } from "react";
import { useImportSeoWorkLinks, useSaveSeoWorkLink, useSeoWork } from "@/api/hooks";
import type {
  SeoWork,
  SeoWorkImportResult,
  SeoWorkLink,
  SeoWorkLinkInput,
  SeoWorkLinkKind,
  SeoWorkLinkRel,
  SeoWorkLinkStatus,
  SeoWorkProject,
} from "@/api/types";
import { Badge, Button, Dialog, ErrorNote, Field, Input, Segmented, Select, Spinner, Table, Td, Textarea, type Tone } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { gunYil, tarihSaat } from "@/lib/format";
import { LOCALE } from "@/i18n/lang";

const t = tr.seoWork.links;
const KINDS = Object.keys(t.kinds) as SeoWorkLinkKind[];
const STATUSES = Object.keys(t.statuses) as SeoWorkLinkStatus[];
const RELS = Object.keys(t.rels) as SeoWorkLinkRel[];

const STATUS_TONE: Record<SeoWorkLinkStatus, Tone> = { yayinda: "info", dogrulandi: "ok", sorunlu: "warn", kaldirildi: "neutral" };

export function LinkStatusBadge({ status }: { status: SeoWorkLinkStatus }) {
  return (
    <span title={t.statusHint[status]}>
      <Badge tone={STATUS_TONE[status]}>{t.statuses[status]}</Badge>
    </span>
  );
}

function RelText({ rel }: { rel: SeoWorkLinkRel }) {
  return (
    <span className={cn("whitespace-nowrap text-xs", rel === "takipli" ? "text-ok" : "text-muted")} title={t.relHint[rel]}>
      {t.rels[rel]}
    </span>
  );
}

/** Adres: alan adından sonrası kısaltılır, tamamı üzerine gelince görünür; yeni sekmede açılır. */
function LinkUrl({ url, label }: { url: string; label?: string }) {
  let text = label;
  if (!text) {
    try {
      const u = new URL(url);
      const path = decodeURIComponent(u.pathname + u.search);
      text = u.hostname.replace(/^www\./, "") + (path === "/" ? "" : path);
    } catch {
      text = url;
    }
  }
  return (
    <a href={url} target="_blank" rel="noreferrer" className="inline-flex max-w-full items-center gap-1 text-accent hover:underline" title={url} onClick={(e) => e.stopPropagation()}>
      <span className="truncate">{text}</span>
      <ExternalLink className="size-3 shrink-0" />
    </a>
  );
}

const linkDate = (l: SeoWorkLink) => l.published_on ?? l.verified_on;

/** Hücre penceresi (çalışma × proje): projenin yayın yerleri. */
export function CellLinks({ work, project, editable }: { work: SeoWork; project: SeoWorkProject; editable: boolean }) {
  const detail = useSeoWork(work.id);
  const [editing, setEditing] = useState<{ link: SeoWorkLink | null } | null>(null);
  const [importing, setImporting] = useState(false);
  const links = (detail.data?.links ?? []).filter((l) => l.project_id === project.id);
  const active = links.filter((l) => l.status !== "kaldirildi");
  return (
    <section className="space-y-2 border-t border-line pt-3">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="flex items-center gap-1.5 text-sm font-medium">
          <Link2 className="size-4 text-muted" />
          {t.title}
        </h3>
        {active.length > 0 && <span className="text-xs text-muted">{t.cellCount(active.length)}</span>}
        {links.length > active.length && <span className="text-xs text-muted">{`· ${t.removedCount(links.length - active.length)}`}</span>}
        {editable && (
          <div className="ml-auto flex gap-2">
            <Button size="sm" icon={<FileUp className="size-4" />} onClick={() => setImporting(true)}>{t.import}</Button>
            <Button size="sm" icon={<Plus className="size-4" />} onClick={() => setEditing({ link: null })}>{t.add}</Button>
          </div>
        )}
      </div>
      {detail.error ? (
        <ErrorNote error={detail.error} />
      ) : !detail.data ? (
        <Spinner />
      ) : links.length === 0 ? (
        <p className="text-sm text-muted">{t.noneInProject}</p>
      ) : (
        <Table head={[t.columns.site, t.columns.url, t.columns.status, t.columns.date]}>
          {links.map((l) => (
            <tr key={l.id} className={cn(l.status === "kaldirildi" && "opacity-60", editable && "cursor-pointer hover:bg-panel-2")} onClick={editable ? () => setEditing({ link: l }) : undefined}>
              <Td className="max-w-40 text-xs">
                <div className="truncate font-medium" title={l.platform ?? l.host}>{l.platform ?? l.host}</div>
                <div className="truncate text-muted">{t.kinds[l.kind]}</div>
              </Td>
              <Td className="max-w-56 text-xs">
                <LinkUrl url={l.url} label={l.title ?? undefined} />
              </Td>
              <Td>
                <LinkStatusBadge status={l.status} />
                <div><RelText rel={l.rel} /></div>
              </Td>
              <Td className="whitespace-nowrap text-xs">{linkDate(l) ? gunYil(linkDate(l)!) : tr.common.dash}</Td>
            </tr>
          ))}
        </Table>
      )}
      {editing && <LinkDialog work={work} project={project} link={editing.link} onClose={() => setEditing(null)} />}
      {importing && <ImportDialog work={work} project={project} onClose={() => setImporting(false)} />}
    </section>
  );
}

interface HostRow {
  key: string;
  host: string;
  platforms: string[];
  kinds: SeoWorkLinkKind[];
  byProject: Map<number, SeoWorkLink[]>;
}

/** Çalışma ayrıntısı: tüm projelerin yayın yerleri — sitelere göre (hangi site hangi projede) ya da tek tek. */
export function WorkLinks({ work, projects, links, editable }: { work: SeoWork; projects: SeoWorkProject[]; links: SeoWorkLink[]; editable: boolean }) {
  const [view, setView] = useState<"host" | "all">("host");
  const [projectId, setProjectId] = useState<number | "">("");
  const [editing, setEditing] = useState<SeoWorkLink | null>(null);
  const names = useMemo(() => new Map(projects.map((p) => [p.id, p])), [projects]);
  const active = links.filter((l) => l.status !== "kaldirildi");
  const hosts = useMemo(() => {
    const map = new Map<string, HostRow>();
    // Aynı platformun projeye özel alt alan adları (x.wordpress.com, y.wordpress.com) tek site sayılır.
    for (const l of links.filter((x) => x.status !== "kaldirildi")) {
      const key = (l.platform ?? l.host).toLocaleLowerCase(LOCALE);
      const row: HostRow = map.get(key) ?? { key, host: l.host, platforms: [], kinds: [], byProject: new Map() };
      if (l.platform && !row.platforms.includes(l.platform)) row.platforms.push(l.platform);
      if (!row.kinds.includes(l.kind)) row.kinds.push(l.kind);
      row.byProject.set(l.project_id, [...(row.byProject.get(l.project_id) ?? []), l]);
      map.set(key, row);
    }
    const label = (h: HostRow) => h.platforms[0] ?? h.host;
    return [...map.values()].sort((a, b) => b.byProject.size - a.byProject.size || label(a).localeCompare(label(b), LOCALE));
  }, [links]);
  const usedProjects = new Set(active.map((l) => l.project_id)).size;
  const shown = links.filter((l) => projectId === "" || l.project_id === projectId);
  const editProject = editing ? names.get(editing.project_id) : undefined;

  return (
    <section className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="flex items-center gap-1.5 text-sm font-medium">
          <Link2 className="size-4 text-muted" />
          {t.title}
        </h3>
        {active.length > 0 && <span className="text-xs text-muted">{t.summary(active.length, hosts.length, usedProjects)}</span>}
        {links.length > 0 && (
          <div className="ml-auto flex items-center gap-2">
            {view === "all" && (
              <Select className="w-44" aria-label={t.allProjects} value={projectId} onChange={(e) => setProjectId(e.target.value ? Number(e.target.value) : "")}>
                <option value="">{t.allProjects}</option>
                {projects.filter((p) => links.some((l) => l.project_id === p.id)).map((p) => (
                  <option key={p.id} value={p.id}>{p.name}</option>
                ))}
              </Select>
            )}
            <Segmented size="sm" label={t.title} value={view} options={{ host: t.byHost, all: t.all }} onChange={setView} />
          </div>
        )}
      </div>
      <p className="text-xs text-muted">{view === "host" && links.length > 0 ? t.hostHint : t.hint}</p>
      {links.length === 0 ? (
        <p className="text-sm text-muted">{t.none}</p>
      ) : view === "host" ? (
        <Table head={[t.columns.site, t.columns.kind, t.columns.projects]}>
          {hosts.map((h) => (
            <tr key={h.key}>
              <Td className="max-w-48 text-xs">
                <div className="truncate font-medium" title={h.host}>{h.platforms[0] ?? h.host}</div>
                {h.platforms.length > 0 && <div className="truncate text-muted">{h.host}</div>}
              </Td>
              <Td className="text-xs">{h.kinds.map((k) => t.kinds[k]).join(", ")}</Td>
              <Td className="text-xs">
                <div className="flex flex-wrap items-center gap-1">
                  {[...h.byProject.entries()].map(([pid, ls]) => (
                    <a
                      key={pid}
                      href={ls[0]!.url}
                      target="_blank"
                      rel="noreferrer"
                      title={ls.map((l) => l.url).join("\n")}
                      className="rounded-md bg-ok-soft px-1.5 py-0.5 text-ok hover:underline"
                    >
                      {names.get(pid)?.name ?? pid}
                      {ls.length > 1 ? ` ×${ls.length}` : ""}
                    </a>
                  ))}
                  <span className="tabular text-muted">{t.hostProjects(h.byProject.size, projects.length)}</span>
                </div>
              </Td>
            </tr>
          ))}
        </Table>
      ) : (
        <Table head={[t.columns.project, t.columns.site, t.columns.url, t.columns.status, t.columns.date]}>
          {shown.map((l) => (
            <tr key={l.id} className={cn(l.status === "kaldirildi" && "opacity-60", editable && "cursor-pointer hover:bg-panel-2")} onClick={editable ? () => setEditing(l) : undefined}>
              <Td className="whitespace-nowrap text-xs font-medium">{names.get(l.project_id)?.name ?? l.project_id}</Td>
              <Td className="max-w-36 text-xs">
                <div className="truncate" title={l.host}>{l.platform ?? l.host}</div>
                <div className="truncate text-muted">{t.kinds[l.kind]}</div>
              </Td>
              <Td className="max-w-56 text-xs">
                <LinkUrl url={l.url} label={l.title ?? undefined} />
              </Td>
              <Td>
                <LinkStatusBadge status={l.status} />
                <div><RelText rel={l.rel} /></div>
              </Td>
              <Td className="whitespace-nowrap text-xs">{linkDate(l) ? gunYil(linkDate(l)!) : tr.common.dash}</Td>
            </tr>
          ))}
        </Table>
      )}
      {editing && editProject && <LinkDialog work={work} project={editProject} link={editing} onClose={() => setEditing(null)} />}
    </section>
  );
}

function LinkDialog({ work, project, link, onClose }: { work: SeoWork; project: SeoWorkProject; link: SeoWorkLink | null; onClose: () => void }) {
  const f = t.form;
  const [v, setV] = useState<SeoWorkLinkInput>({
    url: link?.url ?? "",
    platform: link?.platform ?? null,
    kind: link?.kind ?? (work.category === "backlink" ? "yazi" : "diger"),
    title: link?.title ?? null,
    target_url: link?.target_url ?? (project.primary_domain ? `https://${project.primary_domain}` : null),
    anchor: link?.anchor ?? null,
    rel: link?.rel ?? "bilinmiyor",
    status: link?.status ?? "yayinda",
    published_on: link?.published_on ?? null,
    verified_on: link?.verified_on ?? null,
    note: link?.note ?? null,
  });
  const save = useSaveSeoWorkLink();
  const set = <K extends keyof SeoWorkLinkInput>(key: K, value: SeoWorkLinkInput[K]) => setV((prev) => ({ ...prev, [key]: value }));
  const text = (key: "platform" | "title" | "target_url" | "anchor" | "note") => (value: string) => set(key, value.trim() === "" ? null : value);
  const submit = () => save.mutate({ workId: work.id, projectId: project.id, linkId: link?.id ?? null, body: { ...v, url: v.url.trim() } }, { onSuccess: onClose });
  return (
    <Dialog
      open
      wide
      onClose={onClose}
      title={link ? f.editTitle(project.name) : f.createTitle(project.name)}
      footer={
        <>
          <Button onClick={onClose}>{tr.common.cancel}</Button>
          <Button variant="primary" disabled={!v.url.trim()} busy={save.isPending} onClick={submit}>{tr.common.save}</Button>
        </>
      }
    >
      <div className="space-y-3">
        <Field label={f.url} hint={f.urlHint}>
          <Input value={v.url} maxLength={2000} placeholder="https://" onChange={(e) => set("url", e.target.value)} />
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label={f.platform}>
            <Input value={v.platform ?? ""} maxLength={500} placeholder={f.platformPlaceholder} onChange={(e) => text("platform")(e.target.value)} />
          </Field>
          <Field label={f.kind}>
            <Select value={v.kind} onChange={(e) => set("kind", e.target.value as SeoWorkLinkKind)}>
              {KINDS.map((k) => (
                <option key={k} value={k}>{t.kinds[k]}</option>
              ))}
            </Select>
          </Field>
        </div>
        <Field label={f.title}>
          <Input value={v.title ?? ""} maxLength={500} onChange={(e) => text("title")(e.target.value)} />
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label={f.targetUrl} hint={f.targetUrlHint}>
            <Input value={v.target_url ?? ""} maxLength={2000} onChange={(e) => text("target_url")(e.target.value)} />
          </Field>
          <Field label={f.anchor}>
            <Input value={v.anchor ?? ""} maxLength={500} onChange={(e) => text("anchor")(e.target.value)} />
          </Field>
        </div>
        <div className="grid gap-3 sm:grid-cols-4">
          <Field label={f.status} hint={t.statusHint[v.status]}>
            <Select value={v.status} onChange={(e) => set("status", e.target.value as SeoWorkLinkStatus)}>
              {STATUSES.map((s) => (
                <option key={s} value={s}>{t.statuses[s]}</option>
              ))}
            </Select>
          </Field>
          <Field label={f.rel} hint={t.relHint[v.rel]}>
            <Select value={v.rel} onChange={(e) => set("rel", e.target.value as SeoWorkLinkRel)}>
              {RELS.map((r) => (
                <option key={r} value={r}>{t.rels[r]}</option>
              ))}
            </Select>
          </Field>
          <Field label={f.publishedOn}>
            <Input type="date" value={v.published_on ?? ""} onChange={(e) => set("published_on", e.target.value || null)} />
          </Field>
          <Field label={f.verifiedOn}>
            <Input type="date" value={v.verified_on ?? ""} onChange={(e) => set("verified_on", e.target.value || null)} />
          </Field>
        </div>
        <Field label={f.note}>
          <Textarea value={v.note ?? ""} maxLength={4000} placeholder={f.notePlaceholder} onChange={(e) => text("note")(e.target.value)} />
        </Field>
        {link && <p className="text-xs text-muted">{f.source(t.sources[link.source], link.updated_by ?? tr.common.unknown, tarihSaat(link.updated_at))}</p>}
        <ErrorNote error={save.error} />
      </div>
    </Dialog>
  );
}

function ImportDialog({ work, project, onClose }: { work: SeoWork; project: SeoWorkProject; onClose: () => void }) {
  const d = t.importDialog;
  const [file, setFile] = useState<{ name: string; text: string } | null>(null);
  const [result, setResult] = useState<SeoWorkImportResult | null>(null);
  const run = useImportSeoWorkLinks();
  const send = (text: string, confirm: boolean) => run.mutate({ workId: work.id, projectId: project.id, text, confirm }, { onSuccess: setResult });
  const ready = result !== null && !result.applied && result.new + result.updated > 0;
  return (
    <Dialog
      open
      onClose={onClose}
      title={d.title(project.name)}
      footer={
        <>
          <Button onClick={onClose}>{result?.applied ? tr.common.close : tr.common.cancel}</Button>
          {!result?.applied && (
            <Button variant="primary" disabled={!ready || !file} busy={run.isPending} onClick={() => file && send(file.text, true)}>
              {d.apply}
            </Button>
          )}
        </>
      }
    >
      <div className="space-y-3">
        <p className="text-sm text-muted">{d.hint}</p>
        <div className="flex flex-wrap items-center gap-3">
          <label className="inline-flex cursor-pointer items-center gap-2 rounded-lg border border-line px-3 py-1.5 text-sm hover:bg-panel-2">
            <FileUp className="size-4" />
            {d.choose}
            <input
              type="file"
              accept=".csv,text/csv"
              className="hidden"
              onChange={async (e) => {
                const f = e.target.files?.[0];
                if (!f) return;
                const text = await f.text();
                setFile({ name: f.name, text });
                setResult(null);
                send(text, false);
              }}
            />
          </label>
          {file && <span className="truncate text-xs text-muted">{d.chosen(file.name)}</span>}
        </div>
        {run.isPending && <Spinner />}
        {result && (
          <div className={cn("rounded-lg border px-3 py-2 text-sm", result.applied ? "border-ok/40 bg-ok-soft text-ok" : "border-line bg-panel-2")}>
            {result.applied ? d.done(result.new, result.updated) : result.new + result.updated > 0 ? d.preview(result.new, result.updated, result.unchanged, result.skipped) : d.nothing(result.unchanged)}
          </div>
        )}
        {result && result.problems.length > 0 && (
          <div className="text-xs">
            <p className="font-medium text-warn">{d.problems}</p>
            <ul className="list-disc pl-5 text-muted">
              {result.problems.map((p) => (
                <li key={p}>{p}</li>
              ))}
            </ul>
          </div>
        )}
        <ErrorNote error={run.error} />
      </div>
    </Dialog>
  );
}
