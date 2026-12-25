// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** SEO Çalışmaları (Faz 56): bir sitede yapılan çalışmanın notu ve hangi projede yapıldığını gösteren çizelge.
 * Satırlar çalışmalar, sütunlar projelerdir; hücreye tıklayınca o projedeki durum, tarih, not ve kanıt yazılır. */
import { Archive, ArchiveRestore, ClipboardCheck, Link2, Pencil, Plus, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { type SeoWorkInput, useArchiveSeoWork, useSaveSeoWork, useSeoWork, useSeoWorks, useSetSeoWorkCell } from "@/api/hooks";
import type { SeoWork, SeoWorkCategory, SeoWorkCell, SeoWorkCounts, SeoWorkProject, SeoWorkStatus } from "@/api/types";
import {
  Badge,
  Button,
  Card,
  Dialog,
  EmptyState,
  ErrorNote,
  Field,
  Input,
  Page,
  PageHeader,
  Progress,
  Segmented,
  Select,
  Spinner,
  StatCard,
  Table,
  Td,
  Textarea,
} from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { gun, gunYil, sayi, tarihSaat } from "@/lib/format";
import { CellLinks, WorkLinks } from "./links";
import { SeoWorkPipeline } from "./SeoWorkHud";
import { Evidence, STATUS_ORDER, StatusBadge, StatusIcon } from "./shared";
import "./seowork-hud.css";
import { LOCALE } from "@/i18n/lang";

const t = tr.seoWork;
const CATEGORY_KEYS = Object.keys(t.categories) as SeoWorkCategory[];
const DATED: SeoWorkStatus[] = ["yapildi", "planlandi", "suruyor"];

// Çizelge hücresi: "yapılmadı" kesik çizgili (çoğunluk olduğunda tablo turuncuya boğulmasın), diğerleri dolu.
const CELL_CLASS: Record<SeoWorkStatus, string> = {
  yapilmadi: "border border-dashed border-warn/50 text-warn",
  planlandi: "bg-accent-soft text-accent",
  suruyor: "bg-info-soft text-info",
  yapildi: "bg-ok-soft text-ok",
  gerekmez: "bg-panel-2 text-muted ring-1 ring-line",
};

type Cells = Map<string, SeoWorkCell>;
type LinkCounts = Map<string, number>;
const cellKey = (workId: number, projectId: number) => `${workId}:${projectId}`;

export function SeoWorkPage() {
  const can = useCan();
  const [archived, setArchived] = useState(false);
  const [category, setCategory] = useState<SeoWorkCategory | "">("");
  const [query, setQuery] = useState("");
  const [onlyMissing, setOnlyMissing] = useState(false);
  const [form, setForm] = useState<{ work: SeoWork | null } | null>(null);
  const [editing, setEditing] = useState<{ work: SeoWork; project: SeoWorkProject } | null>(null);
  const [params, setParams] = useSearchParams();
  const detailId = Number(params.get("calisma")) || null;
  const board = useSeoWorks(archived);

  const cells: Cells = useMemo(() => new Map((board.data?.cells ?? []).map((c) => [cellKey(c.work_id, c.project_id), c])), [board.data]);
  const linkCounts: LinkCounts = useMemo(() => new Map((board.data?.link_counts ?? []).map((c) => [cellKey(c.work_id, c.project_id), c.active])), [board.data]);
  const works = useMemo(() => {
    const q = query.trim().toLocaleLowerCase(LOCALE);
    return (board.data?.works ?? []).filter(
      (w) =>
        (!category || w.category === category) &&
        (!q || `${w.title} ${w.description ?? ""}`.toLocaleLowerCase(LOCALE).includes(q)) &&
        (!onlyMissing || w.counts.yapilmadi > 0),
    );
  }, [board.data, category, query, onlyMissing]);

  const openDetail = (id: number | null) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (id === null) next.delete("calisma");
        else next.set("calisma", String(id));
        return next;
      },
      { replace: true },
    );

  const open = (board.data?.works ?? []).filter((w) => w.archived_at === null);
  const sum = (key: keyof SeoWorkCounts) => open.reduce((n, w) => n + w.counts[key], 0);
  const openIds = new Set(open.map((w) => w.id));

  return (
    <Page width="wide">
      <PageHeader
        title={t.title}
        subtitle={t.subtitle}
        actions={
          <>
            <label className="flex items-center gap-2 text-sm text-muted">
              <input type="checkbox" checked={archived} onChange={(e) => setArchived(e.target.checked)} />
              {t.showArchived}
            </label>
            {can.edit && (
              <Button variant="primary" icon={<Plus className="size-4" />} onClick={() => setForm({ work: null })}>
                {t.newWork}
              </Button>
            )}
          </>
        }
      />
      {board.error ? (
        <ErrorNote error={board.error} />
      ) : !board.data ? (
        <Spinner />
      ) : (
        <>
          <div className="seo-hud-stats grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard label={t.stats.works} value={sayi(open.length)} />
            <StatCard label={t.stats.done} value={sayi(sum("yapildi"))} />
            <StatCard label={t.stats.missing} value={sayi(sum("yapilmadi"))} tone={sum("yapilmadi") > 0 ? "warn" : undefined} />
            <StatCard label={t.stats.inProgress} value={sayi(sum("planlandi") + sum("suruyor"))} />
          </div>
          <SeoWorkPipeline counts={open.map((w) => w.counts)} links={board.data.link_counts.filter((l) => openIds.has(l.work_id))} />
          <div className="seo-hud-filters flex flex-wrap items-center gap-3">
            <div className="relative w-64">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 size-4 text-muted" />
              <Input className="w-64 pl-8" value={query} placeholder={t.searchPlaceholder} aria-label={t.searchPlaceholder} onChange={(e) => setQuery(e.target.value)} />
            </div>
            <Select className="w-48" aria-label={t.allCategories} value={category} onChange={(e) => setCategory(e.target.value as SeoWorkCategory | "")}>
              <option value="">{t.allCategories}</option>
              {CATEGORY_KEYS.map((k) => (
                <option key={k} value={k}>{t.categories[k]}</option>
              ))}
            </Select>
            <label className="flex items-center gap-2 text-sm text-muted">
              <input type="checkbox" checked={onlyMissing} onChange={(e) => setOnlyMissing(e.target.checked)} />
              {t.onlyMissing}
            </label>
          </div>
          {board.data.works.length === 0 ? (
            <Card>
              <EmptyState
                icon={<ClipboardCheck className="size-8" />}
                title={t.empty}
                hint={t.emptyHint}
                action={can.edit && <Button icon={<Plus className="size-4" />} onClick={() => setForm({ work: null })}>{t.newWork}</Button>}
              />
            </Card>
          ) : board.data.projects.length === 0 ? (
            <Card><EmptyState title={t.noProjects} /></Card>
          ) : (
            <Matrix
              works={works}
              allWorks={open}
              projects={board.data.projects}
              cells={cells}
              linkCounts={linkCounts}
              canEdit={can.edit}
              onOpenWork={(w) => openDetail(w.id)}
              onEditCell={(work, project) => setEditing({ work, project })}
            />
          )}
          <Legend />
        </>
      )}
      {form && <WorkFormDialog work={form.work} onClose={() => setForm(null)} onSaved={(w) => { setForm(null); if (!form.work) openDetail(w.id); }} />}
      {detailId !== null && (
        <WorkDetailDialog
          workId={detailId}
          onClose={() => openDetail(null)}
          onEdit={(w) => setForm({ work: w })}
          onEditCell={(work, project) => setEditing({ work, project })}
        />
      )}
      {editing && (
        <CellDialog
          work={editing.work}
          project={editing.project}
          cell={cells.get(cellKey(editing.work.id, editing.project.id)) ?? null}
          onClose={() => setEditing(null)}
        />
      )}
    </Page>
  );
}

function Matrix({ works, allWorks, projects, cells, linkCounts, canEdit, onOpenWork, onEditCell }: {
  works: (SeoWork & { counts: SeoWorkCounts; links: { active: number; hosts: number } })[];
  allWorks: SeoWork[];
  projects: SeoWorkProject[];
  cells: Cells;
  linkCounts: LinkCounts;
  canEdit: boolean;
  onOpenWork: (w: SeoWork) => void;
  onEditCell: (w: SeoWork, p: SeoWorkProject) => void;
}) {
  // Sütun başlığındaki sayı açık çalışmalar üzerindendir ("gerekmez" denenler sayılmaz).
  const projectCounts = (p: SeoWorkProject) => {
    let done = 0;
    let all = 0;
    for (const w of allWorks) {
      const status = cells.get(cellKey(w.id, p.id))?.status ?? "yapilmadi";
      if (status === "gerekmez") continue;
      all += 1;
      if (status === "yapildi") done += 1;
    }
    return { done, all };
  };
  return (
    <div className="seo-hud-matrix overflow-auto rounded-xl border border-line bg-panel shadow-sm">
      <table className="w-full border-collapse text-sm">
        <thead className="bg-panel-2 text-left text-xs text-muted">
          <tr>
            <th className="sticky left-0 z-10 min-w-60 bg-panel-2 px-3 py-2 font-medium">{t.workColumn}</th>
            {projects.map((p) => {
              const c = projectCounts(p);
              return (
                <th key={p.id} className="px-1 py-2 text-center align-bottom font-medium">
                  <Link to={`/projeler/${p.id}`} className="mx-auto line-clamp-2 block max-w-24 leading-tight text-ink hover:text-accent hover:underline" title={p.primary_domain ?? p.name}>
                    {p.name}
                  </Link>
                  <span className="tabular block text-[0.6875rem] font-normal">{t.projectDone(c.done, c.all)}</span>
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {works.map((w) => {
            const missing = w.counts.yapilmadi;
            return (
              <tr key={w.id} className={cn("seo-hud-row", w.archived_at && "opacity-60")}>
                <td className="sticky left-0 z-10 bg-panel px-3 py-2 align-top">
                  <button type="button" className="text-left font-medium hover:text-accent hover:underline" onClick={() => onOpenWork(w)}>
                    {w.title}
                  </button>
                  <div className="mt-1 flex flex-wrap items-center gap-1">
                    <Badge tone="accent">{t.categories[w.category] ?? w.category_tr}</Badge>
                    {w.archived_at && <Badge>{t.archivedBadge}</Badge>}
                    <span className={cn("text-xs", missing > 0 ? "text-warn" : "text-ok")}>{missing > 0 ? t.missing(missing) : t.allDone}</span>
                  </div>
                  <div className="mt-1.5 flex items-center gap-2">
                    <div className="w-20 shrink-0"><Progress value={w.counts.applicable ? w.counts.yapildi / w.counts.applicable : 0} /></div>
                    <span className="tabular whitespace-nowrap text-xs text-muted">{t.progress(w.counts.yapildi, w.counts.applicable)}</span>
                  </div>
                  {w.links.active > 0 && (
                    <button type="button" className="mt-1 flex items-center gap-1 text-xs text-muted hover:text-accent hover:underline" onClick={() => onOpenWork(w)}>
                      <Link2 className="size-3.5" />
                      {t.links.rowSummary(w.links.active, w.links.hosts)}
                    </button>
                  )}
                </td>
                {projects.map((p) => (
                  <td key={p.id} className="px-1 py-2 text-center align-middle">
                    <CellChip
                      cell={cells.get(cellKey(w.id, p.id)) ?? null}
                      links={linkCounts.get(cellKey(w.id, p.id)) ?? 0}
                      project={p}
                      work={w}
                      onClick={canEdit && !w.archived_at ? () => onEditCell(w, p) : undefined}
                    />
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
      {works.length === 0 && <EmptyState title={t.noMatch} />}
    </div>
  );
}

function CellChip({ cell, links, project, work, onClick }: { cell: SeoWorkCell | null; links: number; project: SeoWorkProject; work: SeoWork; onClick?: () => void }) {
  const status = cell?.status ?? "yapilmadi";
  const label = t.statuses[status];
  const detail = [label, cell?.work_date ? gunYil(cell.work_date) : null, links > 0 ? t.links.cellCount(links) : null, cell?.note].filter(Boolean).join(" · ");
  const body = (
    <>
      <StatusIcon status={status} />
      {/* Tarihsiz hücre yalnız simge: çok projeli çizelge de pencereye sığar; durum adı üzerine gelince yazar. */}
      {cell?.work_date && <span className="whitespace-nowrap">{gun(cell.work_date)}</span>}
      {cell?.note && <span className="size-1.5 rounded-full bg-current opacity-60" />}
    </>
  );
  const cls = cn("seo-hud-cell mx-auto inline-flex h-8 w-full min-w-16 max-w-24 items-center justify-center gap-1 rounded-md px-1.5 text-xs font-medium", CELL_CLASS[status]);
  if (!onClick) return <span className={cls} data-status={status} title={t.cellReadOnly(project.name, work.title, detail)}>{body}</span>;
  return (
    <button type="button" className={cn(cls, "transition hover:brightness-110 hover:ring-2 hover:ring-accent/40")} data-status={status} title={t.cellHint(project.name, work.title, detail)} onClick={onClick}>
      {body}
    </button>
  );
}

function Legend() {
  return (
    <div className="seo-hud-legend flex flex-wrap items-center gap-2 text-xs text-muted">
      <span>{t.legend}</span>
      {STATUS_ORDER.map((s) => (
        <span key={s} title={t.statusHint[s]}>
          <StatusBadge status={s} />
        </span>
      ))}
    </div>
  );
}

function WorkFormDialog({ work, onClose, onSaved }: { work: SeoWork | null; onClose: () => void; onSaved: (w: SeoWork) => void }) {
  const f = t.form;
  const [title, setTitle] = useState(work?.title ?? "");
  const [category, setCategory] = useState<SeoWorkCategory>(work?.category ?? "backlink");
  const [description, setDescription] = useState(work?.description ?? "");
  const [reference, setReference] = useState(work?.reference ?? "");
  const save = useSaveSeoWork();
  const body: SeoWorkInput = { title: title.trim(), category, description: description.trim() || null, reference: reference.trim() || null };
  return (
    <Dialog
      open
      wide
      onClose={onClose}
      title={work ? f.editTitle : f.createTitle}
      footer={
        <>
          <Button onClick={onClose}>{tr.common.cancel}</Button>
          <Button variant="primary" disabled={!body.title} busy={save.isPending} onClick={() => save.mutate({ id: work?.id ?? null, body }, { onSuccess: onSaved })}>
            {tr.common.save}
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-[1fr_12rem]">
          <Field label={f.title}>
            <Input value={title} maxLength={200} placeholder={f.titlePlaceholder} onChange={(e) => setTitle(e.target.value)} />
          </Field>
          <Field label={f.category}>
            <Select value={category} onChange={(e) => setCategory(e.target.value as SeoWorkCategory)}>
              {CATEGORY_KEYS.map((k) => (
                <option key={k} value={k}>{t.categories[k]}</option>
              ))}
            </Select>
          </Field>
        </div>
        <Field label={f.description} hint={f.descriptionHint}>
          <Textarea className="min-h-48" value={description} maxLength={20000} onChange={(e) => setDescription(e.target.value)} />
        </Field>
        <Field label={f.reference} hint={f.referenceHint}>
          <Input value={reference} maxLength={1000} onChange={(e) => setReference(e.target.value)} />
        </Field>
        <ErrorNote error={save.error} />
      </div>
    </Dialog>
  );
}

function CellDialog({ work, project, cell, onClose }: { work: SeoWork; project: SeoWorkProject; cell: SeoWorkCell | null; onClose: () => void }) {
  const c = t.cell;
  const [status, setStatus] = useState<SeoWorkStatus>(cell?.status ?? "yapildi");
  const [date, setDate] = useState(cell?.work_date ?? "");
  const [note, setNote] = useState(cell?.note ?? "");
  const [evidence, setEvidence] = useState(cell?.evidence ?? "");
  const save = useSetSeoWorkCell();
  const dated = DATED.includes(status);
  const options = Object.fromEntries(STATUS_ORDER.map((s) => [s, t.statuses[s]])) as Record<SeoWorkStatus, string>;
  const submit = () =>
    save.mutate(
      { workId: work.id, projectId: project.id, body: { status, work_date: dated ? date || null : null, note: note.trim() || null, evidence: evidence.trim() || null } },
      { onSuccess: onClose },
    );
  return (
    <Dialog
      open
      wide
      onClose={onClose}
      title={c.title(project.name, work.title)}
      footer={
        <>
          <Button onClick={onClose}>{tr.common.cancel}</Button>
          <Button variant="primary" busy={save.isPending} onClick={submit}>{tr.common.save}</Button>
        </>
      }
    >
      <div className="space-y-3">
        <Field label={c.status} hint={t.statusHint[status]}>
          <div className="overflow-x-auto">
            <Segmented size="sm" label={c.status} value={status} options={options} onChange={setStatus} />
          </div>
        </Field>
        {dated && (
          <Field label={c.date[status as "yapildi" | "planlandi" | "suruyor"]} hint={status === "yapildi" ? c.dateHint : undefined}>
            <div>
              <Input type="date" className="w-48" value={date} onChange={(e) => setDate(e.target.value)} />
            </div>
          </Field>
        )}
        <Field label={c.note}>
          <Textarea value={note} maxLength={4000} placeholder={c.notePlaceholder} onChange={(e) => setNote(e.target.value)} />
        </Field>
        <Field label={c.evidence}>
          <Input value={evidence} maxLength={1000} placeholder={c.evidencePlaceholder} onChange={(e) => setEvidence(e.target.value)} />
        </Field>
        <p className="text-xs text-muted">{cell ? c.lastChange(cell.updated_by ?? tr.common.unknown, tarihSaat(cell.updated_at)) : c.never}</p>
        <ErrorNote error={save.error} />
        <CellLinks work={work} project={project} editable />
      </div>
    </Dialog>
  );
}

function WorkDetailDialog({ workId, onClose, onEdit, onEditCell }: {
  workId: number;
  onClose: () => void;
  onEdit: (w: SeoWork) => void;
  onEditCell: (w: SeoWork, p: SeoWorkProject) => void;
}) {
  const can = useCan();
  const d = t.detail;
  const detail = useSeoWork(workId);
  const archive = useArchiveSeoWork();
  const w = detail.data?.work;
  const cells = new Map((detail.data?.cells ?? []).map((c) => [c.project_id, c]));
  const linkCount = new Map<number, number>();
  for (const l of detail.data?.links ?? []) if (l.status !== "kaldirildi") linkCount.set(l.project_id, (linkCount.get(l.project_id) ?? 0) + 1);
  const editable = can.edit && w !== undefined && w.archived_at === null;
  return (
    <Dialog
      open
      wide
      onClose={onClose}
      title={w?.title ?? t.title}
      footer={
        <>
          {w && can.admin && (
            <Button
              variant="ghost"
              icon={w.archived_at ? <ArchiveRestore className="size-4" /> : <Archive className="size-4" />}
              title={d.archiveHint}
              busy={archive.isPending}
              onClick={() => archive.mutate({ id: w.id, archived: w.archived_at === null })}
            >
              {w.archived_at ? d.unarchive : d.archive}
            </Button>
          )}
          {w && editable && (
            <Button icon={<Pencil className="size-4" />} onClick={() => onEdit(w)}>{d.edit}</Button>
          )}
          <Button onClick={onClose}>{tr.common.close}</Button>
        </>
      }
    >
      {detail.error ? (
        <ErrorNote error={detail.error} />
      ) : !detail.data || !w ? (
        <Spinner />
      ) : (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
            <Badge tone="accent">{t.categories[w.category] ?? w.category_tr}</Badge>
            {w.archived_at && <Badge>{t.archivedBadge}</Badge>}
            <span>{t.progress(w.counts.yapildi, w.counts.applicable)}</span>
            <span>{d.created(w.created_by ?? tr.common.unknown, tarihSaat(w.created_at))}</span>
          </div>
          <section>
            <h3 className="mb-1 text-sm font-medium">{d.notes}</h3>
            {w.description ? <p className="whitespace-pre-wrap text-sm">{w.description}</p> : <p className="text-sm text-muted">{d.noNotes}</p>}
            {w.reference && (
              <p className="mt-2 text-xs">
                <span className="text-muted">{`${d.reference}: `}</span>
                <Evidence value={w.reference} />
              </p>
            )}
          </section>
          <section>
            <h3 className="mb-2 text-sm font-medium">{d.projects}</h3>
            <Table head={[d.columns.project, d.columns.status, d.columns.date, t.links.columns.count, d.columns.note, d.columns.evidence]}>
              {detail.data.projects.map((p) => {
                const c = cells.get(p.id);
                const n = linkCount.get(p.id) ?? 0;
                return (
                  <tr key={p.id} className={cn(editable && "cursor-pointer hover:bg-panel-2")} onClick={editable ? () => onEditCell(w, p) : undefined}>
                    <Td className="whitespace-nowrap font-medium">{p.name}</Td>
                    <Td><StatusBadge status={c?.status ?? "yapilmadi"} /></Td>
                    <Td className="whitespace-nowrap text-xs">{c?.work_date ? gunYil(c.work_date) : tr.common.dash}</Td>
                    <Td className="tabular text-xs">{n > 0 ? sayi(n) : tr.common.dash}</Td>
                    <Td className="text-xs">{c?.note ?? tr.common.dash}</Td>
                    <Td className="text-xs"><Evidence value={c?.evidence ?? null} /></Td>
                  </tr>
                );
              })}
            </Table>
          </section>
          <WorkLinks work={w} projects={detail.data.projects} links={detail.data.links} editable={editable} />
          <section>
            <h3 className="mb-2 text-sm font-medium">{d.history}</h3>
            {detail.data.history.length === 0 ? (
              <p className="text-sm text-muted">{d.noHistory}</p>
            ) : (
              <Table head={[d.columns.when, d.columns.who, d.columns.project, d.columns.change]}>
                {detail.data.history.map((h) => (
                  <tr key={h.id}>
                    <Td className="whitespace-nowrap text-xs text-muted">{tarihSaat(h.created_at)}</Td>
                    <Td className="whitespace-nowrap text-xs">{h.actor ?? tr.common.unknown}</Td>
                    <Td className="whitespace-nowrap text-xs">{h.project_name ?? tr.common.dash}</Td>
                    <Td className="text-xs">
                      {h.to_status_tr ? d.historyLine(h.from_status_tr, h.to_status_tr) : h.note}
                      {h.to_status_tr && h.work_date ? ` · ${gunYil(h.work_date)}` : ""}
                      {h.to_status_tr && h.note ? ` · ${h.note}` : ""}
                    </Td>
                  </tr>
                ))}
              </Table>
            )}
          </section>
          <ErrorNote error={archive.error} />
        </div>
      )}
    </Dialog>
  );
}
