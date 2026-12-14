// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Kontrol Kuyruğu (Faz 64): değişen/yeni eklenen sayfaların tasarım kontrolü (açık/koyu tema × mobil/tablet/masaüstü).
 *  Üstte özet, altında projeye göre gruplu liste; satıra tıklayınca ayrıntı penceresi (işaretleme, not, UI testi,
 *  Claude incelemesi). Eski "strateji kapsamı" görünümü Bulgular'a taşındı (`/api/dashboard/queue` duruyor). */
import { Bot, CircleCheck, ListPlus, MonitorPlay, Settings2 } from "lucide-react";
import { useDeferredValue, useMemo, useState } from "react";
import { useSearchParams } from "react-router";
import { useProjects } from "@/api/hooks";
import { Badge, Button, Card, EmptyState, ErrorNote, Input, Page, PageHeader, RowOpen, Segmented, Select, StatCard, Table, Td } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import {
  type BulkStatusAction,
  type ReviewItem,
  type ReviewTemplate,
  useReviewBulkStatus,
  useReviewBulkUiTest,
  useReviewInspect,
  useReviewItems,
  useReviewSummary,
} from "@/features/queue/api";
import { MiniMatrix } from "@/features/queue/CellMatrix";
import { AddPageDialog, AutoSettingsDialog } from "@/features/queue/QueueDialogs";
import { ReviewDetailDialog, ReviewStatusBadge } from "@/features/queue/ReviewDetailDialog";
import { TemplateHeaderRow } from "@/features/queue/TemplateGroup";
import { HudMeter } from "@/components/HudSignals";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { once, sayi } from "@/lib/format";

const q = tr.queue;
type StatusFilter = "acik" | "sorunlu" | "bekliyor" | "kapali" | "tumu";
interface Outcome {
  ok: string | null;
  warn: string[];
}

function SummarySkeleton() {
  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      {[0, 1, 2, 3].map((i) => <div key={i} className="h-24 animate-pulse rounded-xl border border-line bg-panel" />)}
    </div>
  );
}

function ListSkeleton() {
  return (
    <div className="space-y-3" data-testid="queue-skeleton">
      {[0, 1].map((i) => (
        <div key={i} className="space-y-2 rounded-xl border border-line bg-panel p-4">
          <div className="h-5 w-48 animate-pulse rounded bg-panel-2" />
          {[0, 1, 2].map((j) => <div key={j} className="h-9 animate-pulse rounded bg-panel-2" />)}
        </div>
      ))}
    </div>
  );
}

function Summary() {
  const s = useReviewSummary();
  if (s.isLoading) return <SummarySkeleton />;
  if (s.error || !s.data) return <ErrorNote error={s.error} />;
  const d = s.data;
  const waiting = d.bekliyor + d.inceleniyor;
  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <StatCard label={q.stats.waiting} value={sayi(waiting)} hint={q.stats.waitingHint(d.bekliyor, d.inceleniyor)} tone={waiting > 0 ? "warn" : undefined} />
      <StatCard label={q.stats.problem} value={sayi(d.sorunlu)} hint={q.stats.problemHint} tone={d.sorunlu > 0 ? "bad" : undefined} />
      <StatCard label={q.stats.today} value={sayi(d.today)} hint={q.stats.closedToday(d.closed_today)} />
      <StatCard label={q.stats.inClaude} value={sayi(d.in_claude)} hint={q.stats.inClaudeHint} />
      <div className="sm:col-span-2 lg:col-span-4">
        <HudMeter label={tr.hud.signals.meter.queue} parts={[
          { key: "bekliyor", label: tr.hud.signals.queueParts.bekliyor, value: d.bekliyor, tone: "amber" },
          { key: "inceleniyor", label: tr.hud.signals.queueParts.inceleniyor, value: d.inceleniyor, tone: "cyan" },
          { key: "sorunlu", label: tr.hud.signals.queueParts.sorunlu, value: d.sorunlu, tone: "red" },
        ]} />
      </div>
    </div>
  );
}

function ItemRow({ it, selected, onToggle, onOpen, canEdit }: {
  it: ReviewItem;
  selected: Set<number>;
  onToggle: (id: number) => void;
  onOpen: (id: number) => void;
  canEdit: boolean;
}) {
  const tpl = it.template;
  return (
    <tr className={cn("cursor-pointer hover:bg-panel-2", selected.has(it.id) && "bg-accent-soft")} onClick={() => onOpen(it.id)} data-item={it.id}>
      <Td className="w-8">
        {canEdit && (
          <input type="checkbox" aria-label={q.selectRow(it.path)} checked={selected.has(it.id)} className="size-4 accent-[var(--color-accent)]"
            onClick={(e) => e.stopPropagation()} onChange={() => onToggle(it.id)} />
        )}
      </Td>
      <Td className={cn("max-w-[28rem]", tpl && "pl-6")}>
        <RowOpen className="block truncate font-mono text-xs" title={it.url} onOpen={() => onOpen(it.id)}>{it.path}</RowOpen>
        {tpl ? (
          <span className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-muted">
            {tpl.representative && <Badge tone="info">{q.template.representative}</Badge>}
            <span>{tpl.variant_tr}</span>
            {tpl.ready ? <span className="text-ok">{q.template.ready}</span> : tpl.text_tr && <span className="truncate" title={tpl.text_tr}>{tpl.text_tr}</span>}
          </span>
        ) : (it.reason_tr !== (q.source[it.source] ?? it.source) || it.change_count > 1) && (
          // Neden kaynakla aynıysa (ör. "Elle eklendi") yanındaki sütunu tekrarlamaz.
          <span className="mt-0.5 block truncate text-xs text-muted" title={it.reason_tr}>
            {it.change_count > 1 ? `${it.reason_tr} · ${q.changedTimes(it.change_count)}` : it.reason_tr}
          </span>
        )}
      </Td>
      <Td className="whitespace-nowrap text-xs text-muted">{q.source[it.source] ?? it.source}</Td>
      <Td className="whitespace-nowrap text-xs text-muted">{once(it.last_change_at ?? it.created_at)}</Td>
      <Td><MiniMatrix item={it} /></Td>
      <Td className="whitespace-nowrap">
        <ReviewStatusBadge status={it.status} />
        {(it.claude_run?.status === "kuyrukta" || it.claude_run?.status === "calisiyor") && (
          <Bot className="ml-1.5 inline size-3.5 text-info" aria-label={q.stats.inClaude} />
        )}
      </Td>
    </tr>
  );
}

function ProjectGroup({ name, items, templates, selected, onToggle, onToggleAll, onOpen, onOutcome, canEdit }: {
  name: string;
  items: ReviewItem[];
  templates: ReviewTemplate[];
  selected: Set<number>;
  onToggle: (id: number) => void;
  onToggleAll: (ids: number[], on: boolean) => void;
  onOpen: (id: number) => void;
  onOutcome: (o: Outcome) => void;
  canEdit: boolean;
}) {
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const ids = items.map((i) => i.id);
  const all = ids.every((id) => selected.has(id));
  const problems = items.filter((i) => i.status === "sorunlu").length;
  // Şablon grupları listede önce; grup kapalıyken yalnız temsilciler ve sorunlu sayfalar görünür.
  const byKey = new Map<string, ReviewItem[]>();
  const loose: ReviewItem[] = [];
  for (const it of items) {
    const key = it.template?.key;
    if (key && templates.some((g) => g.key === key)) byKey.set(key, [...(byKey.get(key) ?? []), it]);
    else loose.push(it);
  }
  const row = (it: ReviewItem) => <ItemRow key={it.id} it={it} selected={selected} onToggle={onToggle} onOpen={onOpen} canEdit={canEdit} />;
  return (
    <Card
      title={
        <span className="flex items-center gap-2">
          {name}
          <Badge>{q.pagesCount(items.length)}</Badge>
          {problems > 0 && <Badge tone="bad">{q.problemCount(problems)}</Badge>}
        </span>
      }
    >
      <Table
        head={[
          canEdit ? (
            <input type="checkbox" aria-label={q.selectProject} checked={all} onChange={() => onToggleAll(ids, !all)} className="size-4 accent-[var(--color-accent)]" />
          ) : null,
          q.columns.page, q.columns.source, q.columns.added, q.columns.cells, q.columns.status,
        ]}
      >
        {templates.filter((g) => byKey.has(g.key)).map((g) => {
          const members = byKey.get(g.key) ?? [];
          const open = expanded.has(g.key);
          const shown = open ? members : members.filter((it) => it.template?.representative || it.status === "sorunlu");
          return [
            <TemplateHeaderRow key={`t:${g.key}`} group={g} canEdit={canEdit} expanded={open} hiddenCount={members.length - shown.length}
              onOutcome={onOutcome}
              onToggle={() => setExpanded((s) => {
                const n = new Set(s);
                if (n.has(g.key)) n.delete(g.key);
                else n.add(g.key);
                return n;
              })} />,
            ...shown.map(row),
          ];
        })}
        {loose.map(row)}
      </Table>
    </Card>
  );
}

function BulkBar({ ids, onDone }: { ids: number[]; onDone: (outcome: Outcome) => void }) {
  const status = useReviewBulkStatus();
  const uitest = useReviewBulkUiTest();
  const inspect = useReviewInspect();
  const b = q.bulk;
  const setStatus = (action: BulkStatusAction) =>
    status.mutate({ ids, action }, { onSuccess: (r) => onDone({ ok: b.updated(r.updated.length), warn: r.skipped.map((s) => s.text_tr) }) });
  return (
    <div className="space-y-2 rounded-xl border border-accent/40 bg-accent-soft px-4 py-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-medium">{b.selected(ids.length)}</span>
        <div className="ml-auto flex flex-wrap gap-2">
          <Button size="sm" variant="primary" icon={<Bot className="size-3.5" />} busy={inspect.isPending}
            onClick={() => inspect.mutate(ids, {
              onSuccess: (r) => onDone({
                ok: r.started.length ? q.inspectResult.started(r.started.length) : null,
                warn: r.skipped.map((s) => q.inspectResult.skippedLine(s.project_name ?? tr.common.dash, s.text_tr)),
              }),
            })}>
            {b.inspect}
          </Button>
          <Button size="sm" icon={<MonitorPlay className="size-3.5" />} busy={uitest.isPending}
            onClick={() => uitest.mutate(ids, { onSuccess: (r) => onDone({ ok: b.uitestQueued(r.jobs.length), warn: [] }) })}>
            {b.uitest}
          </Button>
          <Button size="sm" busy={status.isPending && status.variables?.action === "tamam"} onClick={() => setStatus("tamam")}>{b.done}</Button>
          <Button size="sm" busy={status.isPending && status.variables?.action === "atla"} onClick={() => setStatus("atla")}>{b.skip}</Button>
          <Button size="sm" variant="ghost" onClick={() => onDone({ ok: null, warn: [] })}>{b.clear}</Button>
        </div>
      </div>
      <ErrorNote error={status.error ?? uitest.error ?? inspect.error} />
    </div>
  );
}

export function QueuePage() {
  const { edit } = useCan();
  const [params, setParams] = useSearchParams();
  const openId = params.get("kayit") ? Number(params.get("kayit")) : null;
  const [projectId, setProjectId] = useState<number | null>(null);
  const [status, setStatus] = useState<StatusFilter>("acik");
  const [source, setSource] = useState("");
  const [search, setSearch] = useState("");
  const qText = useDeferredValue(search.trim());
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [addOpen, setAddOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [outcome, setOutcome] = useState<Outcome>({ ok: null, warn: [] });
  const projects = useProjects();
  const items = useReviewItems({ project_id: projectId, status, source: source || undefined, q: qText || undefined });

  const groups = useMemo(() => {
    const out: { id: number; name: string; items: ReviewItem[] }[] = [];
    for (const it of items.data?.items ?? []) {
      const last = out[out.length - 1];
      if (last && last.id === it.project_id) last.items.push(it);
      else out.push({ id: it.project_id, name: it.project_name ?? tr.common.dash, items: [it] });
    }
    return out;
  }, [items.data]);

  const visibleIds = new Set((items.data?.items ?? []).map((i) => i.id));
  const picked = [...selected].filter((id) => visibleIds.has(id));
  const filtered = projectId !== null || status !== "acik" || source !== "" || qText !== "";

  const openItem = (id: number | null) => {
    const next = new URLSearchParams(params);
    if (id === null) next.delete("kayit");
    else next.set("kayit", String(id));
    setParams(next, { replace: true });
  };
  const toggle = (id: number) =>
    setSelected((s) => {
      const n = new Set(s);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });
  const toggleAll = (ids: number[], on: boolean) =>
    setSelected((s) => {
      const n = new Set(s);
      for (const id of ids) {
        if (on) n.add(id);
        else n.delete(id);
      }
      return n;
    });

  return (
    <Page>
      <PageHeader
        title={q.title}
        subtitle={q.subtitle}
        actions={
          <>
            <Button size="sm" icon={<Settings2 className="size-3.5" />} onClick={() => setSettingsOpen(true)}>{q.autoSettings}</Button>
            {edit && <Button size="sm" variant="primary" icon={<ListPlus className="size-3.5" />} onClick={() => setAddOpen(true)}>{q.add}</Button>}
          </>
        }
      />
      <Summary />

      <div className="flex flex-wrap items-center gap-2">
        <Select className="w-56" aria-label={q.filters.allProjects} value={projectId ?? ""} onChange={(e) => setProjectId(e.target.value ? Number(e.target.value) : null)}>
          <option value="">{q.filters.allProjects}</option>
          {(projects.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </Select>
        <Segmented<StatusFilter> label={q.filters.status} value={status} options={q.statusFilter} onChange={setStatus} />
        <Select className="w-48" aria-label={q.filters.allSources} value={source} onChange={(e) => setSource(e.target.value)}>
          <option value="">{q.filters.allSources}</option>
          {Object.keys(q.source).map((k) => <option key={k} value={k}>{q.source[k]}</option>)}
        </Select>
        <Input className="w-64" type="search" value={search} placeholder={q.filters.search} aria-label={q.filters.search} onChange={(e) => setSearch(e.target.value)} />
      </div>

      {(outcome.ok || outcome.warn.length > 0) && (
        <div className="space-y-1 text-sm">
          {outcome.ok && <p className="text-ok">{outcome.ok}</p>}
          {outcome.warn.length > 0 && (
            <div className="text-warn">
              <p className="font-medium">{q.inspectResult.skippedTitle}</p>
              <ul className="list-disc pl-5">{outcome.warn.map((w) => <li key={w}>{w}</li>)}</ul>
            </div>
          )}
        </div>
      )}
      {edit && picked.length > 0 && (
        <BulkBar ids={picked} onDone={(o) => {
          setOutcome(o);
          setSelected(new Set());
        }} />
      )}

      {items.isLoading ? <ListSkeleton /> : items.error ? <ErrorNote error={items.error} /> : groups.length === 0 ? (
        <Card>
          <EmptyState
            icon={<CircleCheck className="size-8 text-ok" />}
            title={filtered ? q.emptyFiltered : q.empty}
            hint={filtered ? undefined : q.emptyHint}
            action={!filtered && edit ? <Button size="sm" icon={<ListPlus className="size-3.5" />} onClick={() => setAddOpen(true)}>{q.add}</Button> : undefined}
          />
        </Card>
      ) : (
        <div className="space-y-4">
          {items.data && items.data.total > items.data.items.length && (
            <p className="text-xs text-muted">{q.listLimited(items.data.items.length, items.data.total)}</p>
          )}
          {groups.map((g) => (
            <ProjectGroup key={g.id} name={g.name} items={g.items} selected={selected} onToggle={toggle} onToggleAll={toggleAll}
              templates={(items.data?.templates ?? []).filter((tp) => tp.project_id === g.id)} onOutcome={setOutcome}
              onOpen={openItem} canEdit={edit} />
          ))}
        </div>
      )}

      <ReviewDetailDialog itemId={openId} onClose={() => openItem(null)} />
      {addOpen && (
        <AddPageDialog open onClose={() => setAddOpen(false)} defaultProjectId={projectId}
          onAdded={(id, created) => {
            setOutcome({ ok: created ? q.addDialog.added : q.addDialog.exists, warn: [] });
            openItem(id);
          }} />
      )}
      {settingsOpen && <AutoSettingsDialog open onClose={() => setSettingsOpen(false)} canEdit={edit} />}
    </Page>
  );
}
