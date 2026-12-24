// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Yayın Merkezi: her proje için bilgisayardaki klasör → GitHub → Coolify (canlı) akışı tek satırda.
 * Girişte uzak depolar taranır (fetch); çekme (pull) tek tıkla, commit + push onay penceresiyle yapılır.
 * Coolify okunur; tek yazma onaylı "Yeniden dağıt"tır (Faz 60). Deploy durumu olaylarla ve kısa aralıklı
 * yoklamayla tazelenir. */
import { AlertTriangle, ChevronRight, Download, EyeOff, FolderGit2, GitBranch, Globe, Laptop, ListOrdered, Plus, RefreshCw, RotateCw, Unlink, Upload, X } from "lucide-react";
import { type ReactNode, useMemo, useState } from "react";
import {
  useCoolifyOverview,
  useDeployQueue,
  useDeployQueueCancel,
  useLocalRepoAddFolder,
  useLocalRepoPending,
  useLocalRepoPullAll,
  useLocalRepoPullOne,
  useLocalRepoPushAll,
  useLocalRepoPushOne,
  useLocalRepoQuick,
  useLocalRepoUnmap,
  useLocalRepoVisibility,
  useSetLocalRepoPath,
} from "@/api/hooks";
import type { DeployQueueTrain, LocalRepoResult, LocalRepoRow } from "@/api/types";
import { RefreshingHint, SkeletonBadge, SkeletonBlock, SkeletonLine } from "@/components/Skeleton";
import { Badge, Button, Card, Dialog, EmptyState, ErrorNote, Field, Input, Page, PageHeader, Table, Td } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { once } from "@/lib/format";
import { AddToListDialog } from "./AddToListDialog";
import { CoolifyServersCard, DeployHistoryCard, LiveStage, LiveSummary, RedeployDialog, UnlinkedAppsCard } from "./CoolifyParts";
import { buildRows, type Filter, isNewRepo, type Level, matches, type ReleaseRow, redeployable } from "./release";
import { type PipeContext, ReleasePipeline, RowTrack } from "./ReleasePipeline";
import "./release-hud.css";

const DEFAULT_MESSAGE = "DevKubbe: otomatik commit";
const r = tr.release;
const s = tr.localrepo;
const c = tr.coolify.redeploy;

type Target = { kind: "all"; rows: LocalRepoRow[] } | { kind: "one"; row: LocalRepoRow };

const LEVEL_BORDER: Record<Level, string> = {
  bad: "border-l-bad",
  active: "border-l-info",
  warn: "border-l-warn",
  ok: "border-l-ok",
};

const TILES: { key: Filter; tone: string }[] = [
  { key: "all", tone: "text-ink" },
  { key: "problem", tone: "text-bad" },
  { key: "push", tone: "text-warn" },
  { key: "pull", tone: "text-info" },
  { key: "deploying", tone: "text-info" },
  { key: "drift", tone: "text-warn" },
];

function resultText(x: LocalRepoResult): string {
  const name = x.name ?? `#${x.project_id}`;
  if (!x.ok) return s.resultFail(name, x.error ?? "");
  if (x.queued) return s.resultQueued(name, x.server ?? "", x.position ?? null);
  if (x.pushed) return x.warning ? s.resultWarn(s.resultOk(name, x.committed, !!x.pulled), x.warning) : s.resultOk(name, x.committed, !!x.pulled);
  if (x.pulled) return s.pullOk(name, x.count ?? 0);
  return x.note === s.nothingToPull ? s.pullSkip(name) : s.resultSkip(name);
}

function Results({ results, onClose }: { results: LocalRepoResult[]; onClose: () => void }) {
  if (!results.length) return null;
  return (
    <Card className="rel-results" actions={<Button size="sm" variant="ghost" onClick={onClose}>{tr.common.close}</Button>}>
      <ul className="space-y-1 text-sm">
        {results.map((x) => (
          <li key={x.project_id} data-ok={x.ok} className={x.ok ? "text-ok" : "text-bad"}>{resultText(x)}</li>
        ))}
      </ul>
    </Card>
  );
}

function stageText(c: NonNullable<DeployQueueTrain["current"]>): string {
  if (c.stage === "push") return s.queue.pushing(c.name);
  if (c.stage === "deploy") return s.queue.deploying(c.name);
  return s.queue.busy(c.name);
}

/** Toplu push'un deploy sırası: sunucu başına süren adım ve sıradaki projeler. */
function DeployQueueCard({ trains }: { trains: DeployQueueTrain[] }) {
  const cancel = useDeployQueueCancel();
  const can = useCan();
  if (!trains.length) return null;
  const waiting = trains.some((t) => t.items.length);
  return (
    <Card title={s.queue.title} className="rel-queue"
      actions={waiting && can.edit && (
        <Button size="sm" variant="ghost" icon={<X className="size-3.5" />} title={s.queue.cancelHint}
          busy={cancel.isPending} onClick={() => cancel.mutate(undefined)}>
          {s.queue.cancel}
        </Button>
      )}>
      <p className="mb-2 text-xs text-muted">{s.queue.hint}</p>
      <ul className="space-y-2 text-sm">
        {trains.map((t) => (
          <li key={t.server} className="rel-train flex items-start gap-2" data-stage={t.current?.stage ?? "idle"}>
            <ListOrdered className="mt-0.5 size-4 shrink-0 text-info" />
            <div className="min-w-0">
              <div className="font-semibold">{t.label}</div>
              <div className="text-info">{t.current ? stageText(t.current) : s.queue.waitingIdle}</div>
              <div className="text-xs text-muted">
                {t.items.length ? s.queue.next(t.items.map((i) => i.name).join(", ")) : s.queue.empty}
              </div>
            </div>
          </li>
        ))}
      </ul>
      <ErrorNote error={cancel.error} />
    </Card>
  );
}

function PathInput({ id, compact, agent }: { id: number; compact?: boolean; agent?: boolean }) {
  const [path, setPath] = useState("");
  const local = useSetLocalRepoPath();
  const remote = useLocalRepoAddFolder();
  // Sunucu kipinde yol sunucuya yazılmaz: klasör kişinin bilgisayarındaki ajana tanıtılır.
  const save = agent
    ? { isPending: remote.isPending, error: remote.error, mutate: (b: { id: number; path: string }) => remote.mutate({ path: b.path, project_id: b.id }) }
    : local;
  return (
    <div className="space-y-1">
      <div className="flex gap-1.5">
        <Input value={path} placeholder={s.pathPlaceholder} aria-label={r.folderPath} className={compact ? "h-8 text-xs" : undefined}
          onChange={(e) => setPath(e.target.value)} />
        <Button size="sm" disabled={!path.trim()} busy={save.isPending} onClick={() => save.mutate({ id, path: path.trim() })}>
          {s.save}
        </Button>
      </div>
      <ErrorNote error={save.error} />
    </div>
  );
}

function Stage({ icon, label, children }: { icon: ReactNode; label: string; children: ReactNode }) {
  return (
    <div className="rel-stage min-w-0">
      <div className="rel-stage-label mb-1.5 flex items-center gap-1.5 text-caption font-semibold uppercase tracking-wide text-muted">
        {icon}
        {label}
      </div>
      {children}
    </div>
  );
}

function LocalStage({ row }: { row: ReleaseRow }) {
  const [editing, setEditing] = useState(false);
  const can = useCan();
  const repo = row.repo;
  if (!repo) {
    return editing && can.edit ? <PathInput id={row.id} compact /> : (
      <div className="flex flex-wrap items-center gap-1.5">
        <Badge>{r.local.noPath}</Badge>
        {can.edit && <Button size="sm" variant="ghost" onClick={() => setEditing(true)}>{r.local.setPath}</Button>}
      </div>
    );
  }
  if (repo.error) return <Badge tone="bad" title={repo.error}>{repo.error}</Badge>;
  const fresh = isNewRepo(repo);
  return (
    <div className="space-y-1">
      <div className="flex flex-wrap gap-1">
        {repo.ahead > 0 && <Badge tone="warn">{r.local.ahead(repo.ahead)}</Badge>}
        {fresh ? <Badge title={r.local.noCommitsHint}>{r.local.noCommits}</Badge>
          : !repo.dirty_count && !repo.ahead && <Badge tone="ok">{r.local.clean}</Badge>}
      </div>
      {repo.dirty_count > 0 && (
        <details className="text-xs">
          <summary className="cursor-pointer text-warn">{r.local.dirty(repo.dirty_count)}</summary>
          <ul className="mt-1 max-h-40 overflow-auto font-mono text-muted">
            {repo.dirty_files.map((f) => <li key={f}>{f}</li>)}
          </ul>
        </details>
      )}
      <div className="truncate text-xs text-muted" title={repo.path}>{repo.path}</div>
      {repo.agent_name && <div className="truncate text-xs text-info">{s.onAgent(repo.agent_name)}</div>}
    </div>
  );
}

function RemoteStage({ repo }: { repo: LocalRepoRow | null }) {
  if (!repo) return <span className="text-xs text-muted">{r.remote.noRemote}</span>;
  if (repo.fetch_error) return <Badge tone="bad" title={repo.fetch_error}>{s.fetchError(repo.fetch_error)}</Badge>;
  return (
    <div className="space-y-1">
      {repo.behind > 0 ? <Badge tone="info">{r.remote.behind(repo.behind)}</Badge>
        : isNewRepo(repo) ? <span className="text-xs text-muted">{r.remote.noRemote}</span>
        : !repo.error && <Badge tone="ok">{r.remote.upToDate}</Badge>}
      <div className="truncate font-mono text-xs text-muted">
        {repo.branch ?? tr.common.dash}{repo.upstream && s.upstreamArrow(repo.upstream)}
      </div>
      {repo.remote_repo && <div className="truncate text-xs text-muted">{repo.remote_repo}</div>}
    </div>
  );
}

function LocalSummary({ repo }: { repo: LocalRepoRow | null }) {
  if (!repo) return <Badge>{r.local.noPath}</Badge>;
  if (repo.error) return <Badge tone="bad" title={repo.error}>{r.local.error}</Badge>;
  if (isNewRepo(repo)) return <Badge title={r.local.noCommitsHint}>{r.local.noCommits}</Badge>;
  if (!repo.dirty_count && !repo.ahead) return <Badge tone="ok">{r.local.clean}</Badge>;
  return (
    <div className="flex flex-wrap gap-1">
      {repo.dirty_count > 0 && <Badge tone="warn">{r.local.files(repo.dirty_count)}</Badge>}
      {repo.ahead > 0 && <Badge tone="warn">{r.local.commits(repo.ahead)}</Badge>}
    </div>
  );
}

function RemoteSummary({ repo, scanning }: { repo: LocalRepoRow | null; scanning?: boolean }) {
  if (!repo || repo.error || isNewRepo(repo)) return <span className="text-xs text-muted">{r.remote.noRemote}</span>;
  // Hızlı okumada uzak takip dalları eski olabilir: tarama bitene kadar sonuç yazılmaz.
  if (scanning) return <span title={r.remoteScanning}><SkeletonBadge className="w-20" /></span>;
  if (repo.fetch_error) return <Badge tone="bad" title={repo.fetch_error}>{r.fetchFail}</Badge>;
  if (repo.behind > 0) return <Badge tone="info">{r.remote.behind(repo.behind)}</Badge>;
  return <Badge tone="ok">{r.remote.upToDate}</Badge>;
}

const GRID = "grid gap-3 lg:grid-cols-[minmax(160px,1fr)_minmax(0,1fr)_minmax(0,1fr)_minmax(0,1.3fr)_auto] lg:items-center";

/** Satırın GitHub ve canlı (Coolify) sütunları ayrı yüklenir: gelmeyen sütunda iskelet durur. */
type Pending = { remote: boolean; live: boolean };

/** `onPull`/`onPush` verilmezse (izleyici) o düğme çizilmez. */
function ProjectRow({ row, configured, busy, pulling, queued, pending, ctx, onPull, onPush, onRedeploy }: {
  row: ReleaseRow; configured: boolean; busy: boolean; pulling: boolean; queued?: string; pending: Pending; ctx: PipeContext; onPull?: () => void;
  onPush?: () => void; onRedeploy?: () => void;
}) {
  const [open, setOpen] = useState(false);
  const stop = (fn: () => void) => (e: { stopPropagation: () => void }) => {
    e.stopPropagation();
    fn();
  };
  return (
    <div className={cn("rel-row rounded-xl border border-l-4 border-line bg-panel shadow-sm", LEVEL_BORDER[row.level])} data-level={row.level} data-open={open}>
      {/* Açma/kapama gerçek düğmede (aria-expanded); satıra tıklama yalnız fare kolaylığıdır. Çek/Push/Yeniden dağıt bu
          düğmenin kardeşidir: role="button" içinde düğme ekran okuyucuda okunmuyordu (iç içe etkileşimli öğe). */}
      <div onClick={() => setOpen(!open)} className={cn(GRID, "cursor-pointer rounded-xl px-4 py-2.5 hover:bg-panel-2/60")}>
        <div className="flex min-w-0 items-center gap-1.5">
          <button type="button" aria-expanded={open} title={open ? r.collapse : r.expand}
            className="flex min-w-0 items-center gap-1.5 rounded text-left" onClick={stop(() => setOpen(!open))}>
            <ChevronRight className={cn("size-4 shrink-0 text-muted transition-transform", open && "rotate-90")} />
            <span className="truncate font-semibold">{row.name}</span>
          </button>
          <RowTrack row={row} ctx={ctx} />
        </div>
        <LocalSummary repo={row.repo} />
        <RemoteSummary repo={row.repo} scanning={pending.remote} />
        <div className="flex flex-wrap items-center gap-1">
          {pending.live ? <span title={r.liveLoading}><SkeletonBadge className="w-24" /></span> : (
            <>
              <LiveSummary apps={row.apps} configured={configured} />
              {row.drift.length > 0 && <Badge tone="warn" title={row.drift.join("\n")}>{r.driftBadge}</Badge>}
            </>
          )}
        </div>
        <div className="flex justify-end gap-1.5">
          {onPull && row.pull && !pending.remote && (
            <Button size="sm" icon={<Download className="size-3.5" />} disabled={busy} busy={pulling} onClick={stop(onPull)}>
              {s.pullOne}
            </Button>
          )}
          {onRedeploy && (
            <Button size="sm" icon={<RotateCw className="size-3.5" />} disabled={busy || row.deploying}
              title={row.deploying ? c.deploying : c.hint} onClick={stop(onRedeploy)}>
              {c.button}
            </Button>
          )}
          {queued && <Badge tone="info" title={s.queue.badgeHint(queued)}>{s.queue.badge}</Badge>}
          {onPush && row.push && !queued && (
            <Button size="sm" variant="primary" icon={<Upload className="size-3.5" />} disabled={busy} onClick={stop(onPush)}>
              {s.pushOne}
            </Button>
          )}
        </div>
      </div>
      {open && <RowDetail row={row} configured={configured} pending={pending} />}
    </div>
  );
}

function RowDetail({ row, configured, pending }: { row: ReleaseRow; configured: boolean; pending: Pending }) {
  const vis = useLocalRepoVisibility();
  const unmap = useLocalRepoUnmap();
  const can = useCan();
  return (
    <div className="rel-detail border-t border-line px-4 py-3">
      {can.edit && <div className="mb-3 flex items-center justify-end gap-2">
        <ErrorNote error={vis.error ?? unmap.error} />
        {row.repo?.agent_id && (
          <Button size="sm" variant="ghost" icon={<Unlink className="size-3.5" />} title={s.unmapHint} busy={unmap.isPending}
            onClick={() => unmap.mutate(row.id)}>
            {s.unmap}
          </Button>
        )}
        <Button size="sm" variant="ghost" icon={<EyeOff className="size-3.5" />} title={r.hideHint} busy={vis.isPending}
          onClick={() => vis.mutate({ id: row.id, hidden: true, name: row.name })}>
          {r.hide}
        </Button>
      </div>}
      <div className="grid gap-4 md:grid-cols-3">
        <Stage icon={<Laptop className="size-3.5" />} label={r.stage.local}><LocalStage row={row} /></Stage>
        <Stage icon={<GitBranch className="size-3.5" />} label={r.stage.remote}>
          {pending.remote ? <StageSkeleton label={r.remoteScanning} /> : <RemoteStage repo={row.repo} />}
        </Stage>
        <Stage icon={<Globe className="size-3.5" />} label={r.stage.live}>
          {pending.live ? <StageSkeleton label={r.liveLoading} /> : <LiveStage apps={row.apps} configured={configured} />}
        </Stage>
      </div>
      {row.drift.length > 0 && (
        <div className="mt-3 space-y-1 rounded-lg bg-warn-soft px-3 py-2 text-xs text-warn">
          {row.drift.map((w) => (
            <div key={w} className="flex items-start gap-1.5">
              <AlertTriangle className="mt-0.5 size-3.5 shrink-0" />
              {w}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function StageSkeleton({ label }: { label: string }) {
  return (
    <SkeletonBlock label={label} className="space-y-1.5">
      <SkeletonBadge className="w-24" />
      <SkeletonLine className="w-40" />
      <SkeletonLine className="w-28" />
    </SkeletonBlock>
  );
}

/** İlk yüklemede liste satırlarının iskeleti: gerçek satırla aynı ızgara, aynı yükseklik. */
function ListSkeleton({ count = 5 }: { count?: number }) {
  return (
    <SkeletonBlock label={r.loadingList} className="space-y-2.5">
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="rel-row rounded-xl border border-l-4 border-line bg-panel shadow-sm">
          <div className={cn(GRID, "px-4 py-3")}>
            <div className="flex items-center gap-1.5">
              <SkeletonLine className="size-4 rounded-sm" />
              <SkeletonLine className={i % 2 ? "h-3.5 w-28" : "h-3.5 w-36"} />
            </div>
            <SkeletonBadge className="w-20" />
            <SkeletonBadge className="w-16" />
            <SkeletonBadge className="w-24" />
            <SkeletonLine className="h-8 w-28 justify-self-end rounded-lg" />
          </div>
        </div>
      ))}
    </SkeletonBlock>
  );
}

function ColumnHeader() {
  return (
    <div className={cn(GRID, "rel-colhead hidden px-4 text-caption font-semibold uppercase tracking-wide text-muted lg:grid")}>
      <span className="pl-5">{s.columns.project}</span>
      <span>{r.stage.local}</span>
      <span>{r.stage.remote}</span>
      <span>{r.stage.live}</span>
      <span />
    </div>
  );
}

export function ReleasePage() {
  const q = useLocalRepoPending();
  // Uzak depo taraması uzun sürebilir: o sırada bilgisayardaki durum taramasız okumadan gösterilir.
  const quick = useLocalRepoQuick(!q.data);
  const cq = useCoolifyOverview();
  const dq = useDeployQueue();
  const pushOne = useLocalRepoPushOne();
  const pushAll = useLocalRepoPushAll();
  const pullOne = useLocalRepoPullOne();
  const pullAll = useLocalRepoPullAll();
  const [target, setTarget] = useState<Target | null>(null);
  const [message, setMessage] = useState(DEFAULT_MESSAGE);
  const [results, setResults] = useState<LocalRepoResult[]>([]);
  const [pullingId, setPullingId] = useState<number | null>(null);
  const [filter, setFilter] = useState<Filter>("all");
  const [adding, setAdding] = useState(false);
  const [redeployId, setRedeployId] = useState<number | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  // Yeniden dağıtım Coolify'a yazan tek iştir: yalnız yönetici (sunucu da denetler). Çek/push/klasör ekleme
  // düzenleyiciye açıktır (/api/localrepo/*); izleyici akışı yalnız okur.
  const can = useCan();
  const canRedeploy = can.admin;

  const apps = useMemo(() => cq.data?.apps ?? [], [cq.data]);
  const configured = !!cq.data?.servers.some((sv) => sv.enabled);
  const local = q.data ?? quick.data;
  const { rows, noPath } = useMemo(() => buildRows(local, apps), [local, apps]);
  const pending: Pending = useMemo(() => ({ remote: !q.data, live: cq.isLoading }), [q.data, cq.isLoading]);
  // Liste ilk kez gelirken (yerel durum ya da Coolify henüz yok) iskelet; boş liste ancak ikisi de gelince "boş" sayılır.
  const listLoading = !local || (cq.isLoading && !rows.length);
  const visible = rows.filter((x) => matches(x, filter));
  const agentMode = local?.mode === "agent";
  const trains = useMemo(() => dq.data?.trains ?? [], [dq.data]);
  const queuedAt = useMemo(() => {
    const m = new Map<number, string>();
    for (const t of trains) for (const i of t.items) m.set(i.project_id, t.label);
    return m;
  }, [trains]);
  const ctx: PipeContext = useMemo(
    () => ({ remotePending: pending.remote, livePending: pending.live, configured, queued: new Set(queuedAt.keys()) }),
    [pending, configured, queuedAt],
  );
  const pushable = rows.filter((x) => x.push && !queuedAt.has(x.id)).map((x) => x.repo as LocalRepoRow);
  const pullable = rows.filter((x) => x.pull);
  const pushBusy = pushOne.isPending || pushAll.isPending;
  const busy = pushBusy || pullOne.isPending || pullAll.isPending || q.isFetching;

  const open = (t: Target) => {
    setMessage(DEFAULT_MESSAGE);
    pushOne.reset();
    pushAll.reset();
    setTarget(t);
  };

  const run = () => {
    if (!target) return;
    const msg = message.trim() || DEFAULT_MESSAGE;
    const done = (x: LocalRepoResult[]) => {
      setResults(x);
      setTarget(null);
    };
    if (target.kind === "all") pushAll.mutate(msg, { onSuccess: done });
    else pushOne.mutate({ id: target.row.project_id, message: msg }, { onSuccess: (x) => done([x]) });
  };

  const pull = (id: number) => {
    setPullingId(id);
    pullOne.mutate(id, { onSuccess: (x) => setResults([x]), onSettled: () => setPullingId(null) });
  };

  const refresh = () => {
    void q.refetch();
    void cq.refetch();
  };

  const targetRows = target ? (target.kind === "all" ? target.rows : [target.row]) : [];

  return (
    <Page>
      <PageHeader
        title={r.title}
        subtitle={r.subtitle}
        actions={
          <>
            {q.isFetching ? <RefreshingHint show className="self-center" label={s.scanning} />
              : q.dataUpdatedAt > 0 && <span className="self-center text-xs text-muted">{r.lastScan(once(new Date(q.dataUpdatedAt).toISOString()))}</span>}
            {can.edit && <Button icon={<Plus className="size-4" />} onClick={() => setAdding(true)}>{r.addButton}</Button>}
            <Button icon={<RefreshCw className="size-4" />} busy={q.isFetching} disabled={busy && !q.isFetching} onClick={refresh}>
              {s.refresh}
            </Button>
            {can.edit && (
              <>
                <Button icon={<Download className="size-4" />} disabled={!pullable.length || busy}
                  busy={pullAll.isPending} onClick={() => pullAll.mutate(undefined, { onSuccess: setResults })}>
                  {s.pullAll(pullable.length)}
                </Button>
                <Button variant="primary" icon={<Upload className="size-4" />} disabled={!pushable.length || busy}
                  onClick={() => open({ kind: "all", rows: pushable })}>
                  {s.pushAll(pushable.length)}
                </Button>
              </>
            )}
          </>
        }
      />

      <DeployHistoryCard apps={apps} loading={cq.isLoading} />

      <div className="rel-tiles grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        {TILES.map((t) => {
          const n = rows.filter((x) => matches(x, t.key)).length;
          const active = filter === t.key;
          return (
            <button key={t.key} type="button" title={r.tileHint[t.key]} data-key={t.key}
              onClick={() => setFilter(active ? "all" : t.key)}
              aria-pressed={active} data-tone={n && (t.key === "problem") ? "bad" : n && (t.key === "push" || t.key === "drift") ? "warn" : n ? undefined : "idle"}
              className={cn("ui-stat ui-stat-btn rel-tile rounded-xl border bg-panel p-3 text-left shadow-sm transition-colors hover:bg-panel-2",
                active ? "border-accent ring-1 ring-accent" : "border-line")}>
              {/* Tarama bitmeden sayı yazılmaz: çekilecek/sorunlu sayısı uzak depoya ve Coolify'a bağlı (kural 6). */}
              {pending.remote || pending.live ? <SkeletonLine className="my-1.5 h-6 w-10" />
                : <div className={cn("text-2xl font-semibold tabular-nums", n ? t.tone : "text-muted")}>{n}</div>}
              <div className="text-xs text-muted">{r.tiles[t.key]}</div>
            </button>
          );
        })}
      </div>

      {!listLoading && rows.length > 0 && (
        <ReleasePipeline rows={rows} trains={trains} ctx={ctx} filter={filter} onPick={setFilter} />
      )}
      <Results results={results} onClose={() => setResults([])} />
      <DeployQueueCard trains={trains} />
      {notice && (
        <Card actions={<Button size="sm" variant="ghost" onClick={() => setNotice(null)}>{tr.common.close}</Button>}>
          <p className="text-sm text-ok">{notice}</p>
        </Card>
      )}
      {/* Push hatası onay penceresinde görünür; pencere kapandıysa sayfada da kalır (ancak yeni push açılınca sıfırlanır). */}
      <ErrorNote error={q.error ?? pullOne.error ?? pullAll.error ?? (target ? null : pushOne.error ?? pushAll.error) ?? cq.error} />

      {local?.mode === "agent" && !(local.agents ?? []).length && (
        <div className="rounded-lg border border-warn/30 bg-warn-soft px-3 py-2 text-sm text-warn">
          <div className="font-semibold">{s.noAgentTitle}</div>
          <div className="text-xs">{s.noAgentHint}</div>
        </div>
      )}
      {listLoading ? (
        !q.error && (
          <div className="space-y-2.5">
            <ColumnHeader />
            <ListSkeleton />
          </div>
        )
      ) : !rows.length ? (
        <Card>
          <EmptyState icon={<FolderGit2 className="size-6" />} title={s.noneTitle} hint={agentMode ? s.unconfiguredHintAgent : s.unconfiguredHint}
            action={can.edit ? <Button icon={<Plus className="size-4" />} onClick={() => setAdding(true)}>{r.addButton}</Button> : undefined} />
        </Card>
      ) : (
        <div className="space-y-2.5">
          {pending.remote && <RefreshingHint show label={r.partial} />}
          {filter !== "all" && (
            <div className="flex items-center gap-2 text-sm">
              <span className="text-muted">{r.filtered(r.tiles[filter], visible.length)}</span>
              <Button size="sm" variant="ghost" onClick={() => setFilter("all")}>{r.clearFilter}</Button>
            </div>
          )}
          {!visible.length && <p className="text-sm text-muted">{r.emptyFilter}</p>}
          {visible.length > 0 && <ColumnHeader />}
          {visible.map((x) => (
            <ProjectRow key={x.id} row={x} configured={configured} busy={busy} pulling={pullingId === x.id} pending={pending}
              queued={queuedAt.get(x.id)} ctx={ctx} onPull={can.edit ? () => pull(x.id) : undefined}
              onPush={can.edit ? () => x.repo && open({ kind: "one", row: x.repo }) : undefined}
              onRedeploy={canRedeploy && redeployable(x.apps).length ? () => { setNotice(null); setRedeployId(x.id); } : undefined} />
          ))}
        </div>
      )}

      <h2 className="rel-settings-title pt-2 text-base font-semibold">{r.settingsTitle}</h2>
      <CoolifyServersCard data={cq.data} loading={cq.isLoading} />
      {noPath.length > 0 && (
        <Card title={s.unconfiguredTitle}>
          <p className="mb-3 text-sm text-muted">{agentMode ? s.unconfiguredHintAgent : s.unconfiguredHint}</p>
          <Table head={[s.columns.project, ""]}>
            {noPath.map((u) => (
              <tr key={u.project_id}>
                <Td className="font-medium">{u.name}</Td>
                <Td className="w-full">{can.edit && <PathInput id={u.project_id} agent={agentMode} />}</Td>
              </tr>
            ))}
          </Table>
        </Card>
      )}
      <UnlinkedAppsCard apps={apps} />

      <RedeployDialog key={redeployId ?? 0} row={rows.find((x) => x.id === redeployId) ?? null} onClose={() => setRedeployId(null)}
        onDone={(msg) => { setRedeployId(null); setNotice(msg); }} />
      <AddToListDialog open={adding} onClose={() => setAdding(false)} apps={apps} hidden={local?.hidden ?? []} />

      <Dialog
        open={target !== null}
        onClose={() => !pushBusy && setTarget(null)}
        title={target?.kind === "one" ? s.confirmOneTitle(target.row.name) : s.confirmAllTitle}
        footer={
          <>
            <Button variant="ghost" disabled={pushBusy} onClick={() => setTarget(null)}>{tr.common.cancel}</Button>
            <Button variant="danger" busy={pushBusy} onClick={run}>{s.confirm}</Button>
          </>
        }
      >
        <p className="text-sm leading-relaxed">{s.confirmBody}</p>
        {target?.kind === "all" && targetRows.length > 1 && <p className="mt-2 text-sm leading-relaxed text-info">{s.confirmAllQueue}</p>}
        <div className="mt-3 text-sm">
          <div className="mb-1 font-medium">{s.projects}</div>
          <ul className="list-inside list-disc text-muted">
            {targetRows.map((x) => (
              <li key={x.project_id}>{x.name}{s.targetLine(x.branch, x.dirty_count, x.ahead, x.behind)}</li>
            ))}
          </ul>
        </div>
        <div className="mt-3">
          <Field label={s.message}>
            <Input value={message} maxLength={200} onChange={(e) => setMessage(e.target.value)} />
          </Field>
        </div>
        <div className="mt-3"><ErrorNote error={pushOne.error ?? pushAll.error} /></div>
      </Dialog>
    </Page>
  );
}
