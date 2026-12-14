// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Değişiklik akışı ve son taramalar (Değişiklikler sayfasında ve proje sekmesinde ortak).
 * Düzen: son 7 günün özeti → tek satır süzgeç → günlere göre gruplu liste (satıra tıklayınca ESKİ → YENİ ayrıntı);
 * tarama koşuları ikincil, katlanır bölümde. */
import { ChevronRight, GitCompare } from "lucide-react";
import { useMemo, useState } from "react";
import { useChangeFeed, useChangeSummary, useCrawlRuns, useProjects } from "@/api/hooks";
import type { ChangeKind, PageChange } from "@/api/types";
import { Badge, Button, Card, EmptyState, ErrorNote, Segmented, Select, StatCard, Switch } from "@/components/ui";
import { HudMeter } from "@/components/HudSignals";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { kacGunOnce, saat, sayi, tarihSaat } from "@/lib/format";
import { ChangeDetailDialog } from "./ChangeDetailDialog";
import { ChangeStream, dayAnchor } from "./ChangesHud";
import "./changes-hud.css";
import { ChangeKindBadge, changeSummary, RunDetailDialog, RunsTable } from "./shared";
import { LOCALE, TIME_ZONE } from "@/i18n/lang";

const c = tr.crawl.changes;
const PAGE_SIZE = 50;
const SUMMARY_DAYS = 7;
/** Özet kartlarının sırası: kullanıcının en çok sorduğu üç soru (yeni / değişen / kalkan) önce. */
const SUMMARY_KINDS: ChangeKind[] = ["new", "changed", "removed", "redirected", "returned"];
const SUMMARY_TONE: Partial<Record<ChangeKind, "bad" | "warn">> = { removed: "bad", redirected: "warn" };

type KindFilter = ChangeKind | "all";

export function ChangesList({ projectId }: { projectId?: number }) {
  const projects = useProjects();
  const [project, setProject] = useState<number | undefined>(projectId);
  const [kind, setKind] = useState<KindFilter>("all");
  const [important, setImportant] = useState(true);
  const [open, setOpen] = useState<number | null>(null);
  const scope = projectId ?? project;
  const summary = useChangeSummary({ projectId: scope, important: important ? true : undefined, days: SUMMARY_DAYS });
  const feed = useChangeFeed({ projectId: scope, kind: kind === "all" ? "" : kind, important: important ? true : undefined }, PAGE_SIZE);
  const rows = useMemo(() => feed.data?.pages.flat() ?? [], [feed.data]);
  const groups = useMemo(() => groupByDay(rows), [rows]);
  const showProject = scope === undefined;
  const filtered = kind !== "all" || important;
  const kindOptions = { all: c.allKinds, ...Object.fromEntries(SUMMARY_KINDS.map((k) => [k, tr.crawl.changeKind[k]])) } as Record<KindFilter, string>;
  const scopeName = scope ? (projects.data ?? []).find((p) => p.id === scope)?.name : c.scopeAll;
  const caption = [c.lastDays(SUMMARY_DAYS), projectId === undefined ? scopeName : null, important ? c.scopeImportant : null]
    .filter(Boolean).join(" · ");

  return (
    <div className="chg-root space-y-5">
      <section className="chg-summary" aria-label={caption}>
        <h2 className="mb-2 text-xs font-medium text-muted">{caption}</h2>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
          {SUMMARY_KINDS.map((k) => {
            if (summary.isLoading) return <div key={k} className="h-[5.25rem] animate-pulse rounded-xl border border-line bg-panel-2" />;
            const n = summary.data?.counts[k];
            return (
              <StatCard key={k} label={c.summaryKind[k]} value={n === null || n === undefined ? undefined : sayi(n)}
                tone={n ? SUMMARY_TONE[k] : undefined} />
            );
          })}
        </div>
        {summary.data && (
          <div className="mt-3">
            <HudMeter label={tr.hud.signals.changesLabel} legend={false} parts={SUMMARY_KINDS.map((k) => ({
              key: k,
              label: c.summaryKind[k] ?? k,
              value: summary.data.counts[k] ?? 0,
              tone: k === "removed" ? "red" : k === "redirected" ? "amber" : k === "new" ? "teal" : k === "returned" ? "magenta" : "cyan",
            }))} />
          </div>
        )}
      </section>

      {!feed.isLoading && !feed.error && (
        <ChangeStream rows={rows} hasMore={Boolean(feed.hasNextPage)}
          onJump={(key) => document.getElementById(dayAnchor(key))?.scrollIntoView?.({ behavior: "smooth", block: "start" })} />
      )}

      <Card className="chg-feed">
        <div className="flex flex-wrap items-center gap-2">
          {projectId === undefined && (
            <div className="w-52">
              <Select aria-label={c.allProjects} value={project ?? ""} onChange={(e) => setProject(e.target.value ? Number(e.target.value) : undefined)}>
                <option value="">{c.allProjects}</option>
                {(projects.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </Select>
            </div>
          )}
          <Segmented label={c.kindFilter} value={kind} options={kindOptions} onChange={setKind} />
          <div className="ml-auto flex items-center gap-2 text-sm" title={c.importantHint}>
            <Switch checked={important} onChange={setImportant} label={c.importantOnly} title={c.importantHint} />
            <span aria-hidden>{c.importantOnly}</span>
          </div>
        </div>

        <div className="mt-4">
          <ErrorNote error={feed.error} />
          {feed.isLoading ? <ListSkeleton /> : rows.length === 0 ? (
            summary.data?.measured === false || !filtered
              ? <EmptyState icon={<GitCompare className="size-8" />} title={c.empty} hint={c.emptyHint} />
              : <EmptyState icon={<GitCompare className="size-8" />} title={c.emptyFiltered} hint={c.emptyFilteredHint} />
          ) : (
            <div className={cn("space-y-4", feed.isPlaceholderData && "opacity-60")}>
              {groups.map((g) => (
                <section key={g.key} id={dayAnchor(g.key)} className="chg-group" aria-label={g.label}>
                  <h3 className="chg-day mb-1.5 flex items-baseline gap-2 text-xs font-semibold">
                    <span>{g.label}</span>
                    <span className="font-normal text-muted">{c.dayCount(g.items.length)}</span>
                  </h3>
                  <ul className="chg-list divide-y divide-line overflow-hidden rounded-lg border border-line">
                    {g.items.map((ch) => (
                      <ChangeRow key={ch.id} ch={ch} showProject={showProject} showMinor={!important} onOpen={() => setOpen(ch.id)} />
                    ))}
                  </ul>
                </section>
              ))}
              {feed.hasNextPage && (
                <div className="text-center">
                  <Button size="sm" busy={feed.isFetchingNextPage} onClick={() => void feed.fetchNextPage()}>{c.more}</Button>
                </div>
              )}
            </div>
          )}
        </div>
      </Card>
      <ChangeDetailDialog changeId={open} onClose={() => setOpen(null)} />
    </div>
  );
}

function ChangeRow({ ch, showProject, showMinor, onOpen }: { ch: PageChange; showProject: boolean; showMinor: boolean; onOpen: () => void }) {
  return (
    <li className="chg-row" data-kind={ch.kind}>
      <button type="button" onClick={onOpen} title={c.openHint}
        className="chg-row-btn flex w-full items-start gap-3 px-3 py-2.5 text-left transition-colors hover:bg-panel-2">
        <span className="tabular w-11 shrink-0 pt-0.5 text-xs text-muted">{saat(ch.detected_at)}</span>
        <span className="w-28 shrink-0"><ChangeKindBadge kind={ch.kind} /></span>
        <span className="min-w-0 flex-1">
          <span className="block truncate font-mono text-xs text-accent" title={ch.url}>{ch.path ?? ch.url}</span>
          <span className="mt-0.5 block truncate text-sm text-muted">{changeSummary(ch)}</span>
        </span>
        {showMinor && !ch.important && <Badge title={c.minorHint}>{c.minor}</Badge>}
        {showProject && <span className="max-w-40 shrink-0 truncate pt-0.5 text-xs text-muted">{ch.project_name}</span>}
        <ChevronRight className="mt-0.5 size-4 shrink-0 text-muted" />
      </button>
    </li>
  );
}

function ListSkeleton() {
  return (
    <div className="space-y-4" aria-busy="true">
      {[0, 1].map((g) => (
        <div key={g}>
          <div className="mb-1.5 h-3.5 w-28 animate-pulse rounded bg-panel-2" />
          <div className="divide-y divide-line rounded-lg border border-line">
            {[0, 1, 2].map((r) => (
              <div key={r} className="flex items-center gap-3 px-3 py-3">
                <div className="h-3 w-10 animate-pulse rounded bg-panel-2" />
                <div className="h-5 w-24 animate-pulse rounded-full bg-panel-2" />
                <div className="flex-1 space-y-1.5">
                  <div className="h-3 w-2/5 animate-pulse rounded bg-panel-2" />
                  <div className="h-3 w-3/5 animate-pulse rounded bg-panel-2" />
                </div>
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}

const DAY_KEY = new Intl.DateTimeFormat("en-CA", { year: "numeric", month: "2-digit", day: "2-digit", timeZone: TIME_ZONE });
const DAY_LABEL = new Intl.DateTimeFormat(LOCALE, { day: "numeric", month: "long", weekday: "long", timeZone: TIME_ZONE });
const DAY_LABEL_YEAR = new Intl.DateTimeFormat(LOCALE, { day: "numeric", month: "long", year: "numeric", weekday: "long", timeZone: TIME_ZONE });

/** Türkiye takvim gününe göre gruplar (Bugün, Dün, "4 Kasım Çarşamba"); liste yeniden eskiye sıralı geldiği için gruplar da öyle. */
export function groupByDay(rows: PageChange[], now: Date = new Date()): { key: string; label: string; items: PageChange[] }[] {
  const out = new Map<string, { key: string; label: string; items: PageChange[] }>();
  for (const ch of rows) {
    const d = new Date(ch.detected_at);
    const key = Number.isNaN(d.getTime()) ? "" : DAY_KEY.format(d);
    let g = out.get(key);
    if (!g) {
      g = { key, label: dayLabel(ch.detected_at, d, now), items: [] };
      out.set(key, g);
    }
    g.items.push(ch);
  }
  return [...out.values()];
}

function dayLabel(iso: string, d: Date, now: Date): string {
  if (Number.isNaN(d.getTime())) return tr.common.dash;
  const ago = kacGunOnce(iso, now);
  if (ago === 0) return c.today;
  if (ago === 1) return c.yesterday;
  return (DAY_KEY.format(d).slice(0, 4) === DAY_KEY.format(now).slice(0, 4) ? DAY_LABEL : DAY_LABEL_YEAR).format(d);
}

/** Tarama koşuları: ikincil bilgi, varsayılan kapalı; başlıkta son taramanın zamanı ve durumu görünür. */
export function RunsCard({ projectId }: { projectId?: number }) {
  const runs = useCrawlRuns(projectId, 15);
  const [expanded, setExpanded] = useState(false);
  const [open, setOpen] = useState<number | null>(null);
  const list = runs.data ?? [];
  const last = list[0];
  return (
    <section className="chg-runs rounded-xl border border-line bg-panel shadow-sm">
      <button type="button" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}
        className="flex min-h-14 w-full items-center gap-2 px-4 py-2 text-left">
        <ChevronRight className={cn("size-4 shrink-0 text-muted transition-transform", expanded && "rotate-90")} />
        <h2 className="text-title font-semibold">{c.runs}</h2>
        <span className="min-w-0 flex-1 truncate text-xs text-muted">
          {last
            ? c.runsLast(tarihSaat(last.started_at), tr.crawl.runStatus[last.status] ?? last.status)
            : runs.error
              ? tr.common.dash
              : runs.data
                ? c.noRuns
                : null}
        </span>
        <span className="shrink-0 text-xs text-muted">{expanded ? c.runsHide : c.runsShow}</span>
      </button>
      {expanded && (
        <div className="border-t border-line p-4">
          {runs.isLoading ? (
            <div className="h-24 animate-pulse rounded-lg bg-panel-2" />
          ) : runs.error ? (
            <ErrorNote error={runs.error} />
          ) : list.length === 0 ? (
            <p className="text-sm text-muted">{c.noRuns}</p>
          ) : (
            <RunsTable runs={list} onOpen={setOpen} />
          )}
        </div>
      )}
      <RunDetailDialog runId={open} onClose={() => setOpen(null)} />
    </section>
  );
}
