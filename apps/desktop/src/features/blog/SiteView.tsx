// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Seçilen sitenin paneli: kısa başlık (durum + iki eylem), altında sekmeler. "Yazılar" asıl iştir: süzgeç
 * çipleri, arama/sıralama ve yayına alma tek araç satırında, altında tablo. Hazırlık taslakları ve kaynak
 * ayarları ayrı sekmededir. */
import { ExternalLink, Newspaper, RefreshCw, Rocket, Search } from "lucide-react";
import { useDeferredValue, useMemo, useState } from "react";
import { useBlogPosts, useBlogRecheckAll, useBlogRefresh, useBlogSetSource } from "@/api/hooks";
import type { BlogAdapter, BlogPostsResponse } from "@/api/types";
import { Badge, Button, Dialog, EmptyState, ErrorNote, Input, Select, Tabs, type TabItem } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { once, sayi } from "@/lib/format";
import { useTabParam } from "@/lib/useTabParam";
import { type BlogFilter, type BlogSort, firstDrafts, ISSUE_FILTERS, MAIN_FILTERS, matches, searchMatch, sortPosts, sourceUnknown } from "./blog";
import { BlogCadence } from "./BlogCadence";
import { BlogPostDialog } from "./BlogPostDialog";
import { type ChipTone, FilterChip, Notice, ReleaseLink, SiteSkeleton } from "./parts";
import { PostTable } from "./PostTable";
import { PublishDialog } from "./PublishDialog";
import { StagingSection } from "./StagingSection";

const b = tr.blog;

const ADAPTERS: BlogAdapter[] = ["ts_metadata", "frontmatter_md", "ts_post_files", "ts_array", "crawl_only"];
const SORTS: BlogSort[] = ["newest", "oldest", "words", "images", "links", "title"];
const TAB_KEYS = ["posts", "staging", "source"] as const;
type TabKey = (typeof TAB_KEYS)[number];

const CHIP_TONE: Record<BlogFilter, ChipTone> = {
  all: "ink", live: "ok", draft: "ink", problem: "bad", push_pending: "warn", missing_live: "bad", broken: "bad",
  images: "warn", short: "warn", orphan: "warn", unchecked: "info", needs_image: "warn",
};

function LiveJobNote({ data }: { data: BlogPostsResponse }) {
  const job = data.live_job;
  if (!job) return null;
  if (job.status === "queued") return <Badge tone="info">{b.liveJob.queued}</Badge>;
  if (job.status === "running") return <Badge tone="info">{b.liveJob.running}</Badge>;
  if (job.status === "retrying") return <Badge tone="warn">{b.liveJob.retrying}</Badge>;
  if (job.status === "completed") return <span>{b.liveJob.done(once(job.finished_at))}</span>;
  return <Badge tone="warn">{b.liveJob.failed}</Badge>;
}

function SourceTab({ id, data }: { id: number; data: BlogPostsResponse }) {
  const setSource = useBlogSetSource();
  const can = useCan();
  const src = data.source;
  return (
    <section className="hud-panel">
      <dl className="hud-bsrc grid gap-x-6 gap-y-4 text-sm sm:grid-cols-[12rem_1fr]">
        <dt className="pt-2 text-muted">{b.source}</dt>
        <dd className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <div className="w-full max-w-md">
              <Select aria-label={b.source} value={src.mode === "auto" ? "auto" : src.adapter} disabled={setSource.isPending || !can.edit}
                onChange={(e) => setSource.mutate({ id, adapter: e.target.value as BlogAdapter | "auto" })}>
                <option value="auto">{`${b.sourceAuto}: ${b.adapters[src.adapter]}`}</option>
                {ADAPTERS.map((a) => <option key={a} value={a}>{b.adapters[a]}</option>)}
              </Select>
            </div>
            {src.mode === "manual" && <Badge>{b.sourceManual}</Badge>}
          </div>
          <p className="text-xs text-muted">{b.sourceHint}</p>
        </dd>
        <dt className="text-muted">{can.server ? b.repoPathServer : b.repoPath}</dt>
        <dd className="break-all font-mono text-xs">
          {src.repo_path ?? <span className="font-sans text-muted">{can.server ? b.noRepoServer : b.noRepo}</span>}
        </dd>
        <dt className="text-muted">{b.lastScanLabel}</dt>
        <dd>{src.last_scan_at ? once(src.last_scan_at) : tr.common.dash}</dd>
        <dt className="text-muted">{b.lastLiveLabel}</dt>
        <dd>{src.last_live_check_at ? once(src.last_live_check_at) : tr.common.dash}</dd>
      </dl>
      {src.adapter === "crawl_only" && <p className="mt-4 text-sm text-muted">{sourceUnknown(src) ? b.sourceUnknownHint : b.crawlOnlyHint}</p>}
      <div className="mt-3"><ErrorNote error={setSource.error} /></div>
    </section>
  );
}

export function SiteView({ id }: { id: number }) {
  const q = useBlogPosts(id);
  const refresh = useBlogRefresh();
  const recheck = useBlogRecheckAll();
  const can = useCan();
  const [tab, setTab] = useTabParam(TAB_KEYS, "posts");
  const [filter, setFilter] = useState<BlogFilter>("all");
  const [sort, setSort] = useState<BlogSort>("newest");
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [pickN, setPickN] = useState(10);
  const [publishing, setPublishing] = useState<string[] | null>(null);
  const [detail, setDetail] = useState<string | null>(null);
  const [confirmRecheck, setConfirmRecheck] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  const data = q.data;
  const posts = useMemo(() => data?.posts ?? [], [data]);
  // Arama kutusu hemen güncellenir; uzun liste süzmesi ertelenmiş değerle yapılır (yazarken takılmasın).
  const deferredSearch = useDeferredValue(search);
  const visible = useMemo(
    () => sortPosts(posts.filter((p) => matches(p, filter) && searchMatch(p, deferredSearch)), sort),
    [posts, filter, deferredSearch, sort]);

  if (q.isLoading) return <SiteSkeleton />;
  if (!data) return <ErrorNote error={q.error} />;
  const src = data.source;
  const counts = data.counts;
  const canPublish = src.can_publish && can.edit;
  // Sunucuda yayına alma isteyenin ajanında çalışır (Faz 44): projenin klasörü bağlı ajan yoksa nedeni yazılır.
  const needsAgent = can.server && can.edit && !src.can_publish && !!src.repo_path && src.adapter !== "crawl_only"
    && counts.draft > 0;
  const publishedCount = counts.published;
  const pushPending = counts.push_pending;
  const issueChips = ISSUE_FILTERS.filter((f) => counts[f] > 0 || filter === f);
  const pick = (f: BlogFilter) => setFilter(filter === f && f !== "all" ? "all" : f);

  const tabs: TabItem<TabKey>[] = [
    { key: "posts", label: b.tabs.posts, badge: <Badge>{sayi(counts.all)}</Badge> },
    ...(data.staging ? [{
      key: "staging" as const, label: b.tabs.staging,
      badge: data.staging.counts ? <Badge tone={data.staging.counts.similar + data.staging.counts.same_slug > 0 ? "warn" : "neutral"}>
        {sayi(data.staging.counts.all)}
      </Badge> : undefined,
    }] : []),
    { key: "source", label: b.tabs.source },
  ];
  const current: TabKey = tab === "staging" && !data.staging ? "posts" : tab;

  return (
    <div className="hud-blog-view">
      <section className="hud-panel hud-blog-head">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0 space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="hud-blog-title">{data.project.name}</h2>
              {data.project.domain && (
                <a href={`https://${data.project.domain}`} target="_blank" rel="noreferrer"
                  className="inline-flex items-center gap-1 text-sm text-muted hover:text-accent hover:underline">
                  {data.project.domain}
                  <ExternalLink className="size-3.5" />
                </a>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
              <span title={src.repo_path ?? b.noRepo}>{b.adapters[src.adapter]}</span>
              {src.last_scan_at && <span>{b.lastScan(once(src.last_scan_at))}</span>}
              <LiveJobNote data={data} />
            </div>
          </div>
          {can.edit && <div className="flex flex-wrap gap-2">
            <Button icon={<RefreshCw className="size-4" />} busy={refresh.isPending} title={b.refreshHint}
              onClick={() => refresh.mutate(id, { onSuccess: (r) => setMessage(r.queued ? b.queued(r.queued) : b.nothingQueued) })}>
              {b.refresh}
            </Button>
            <Button disabled={!publishedCount} onClick={() => setConfirmRecheck(true)}>{b.recheckAll}</Button>
          </div>}
        </div>
        {src.last_error && <p className="hud-berr mt-3 rounded-lg bg-bad-soft px-3 py-2 text-sm text-bad">{src.last_error}</p>}
        {src.adapter === "crawl_only" && <p className="mt-3 text-xs text-muted">{sourceUnknown(src) ? b.sourceUnknownShort : b.crawlOnlyShort}</p>}
        {!src.repo_path && src.adapter !== "crawl_only" && <p className="mt-3 text-xs text-warn">{can.server ? b.noRepoServer : b.noRepo}</p>}
        {needsAgent && <p className="mt-3 text-xs text-muted">{b.publishNeedsAgent}</p>}
        <ErrorNote error={refresh.error ?? recheck.error} />
        <BlogCadence posts={posts} />
      </section>

      {message && (
        <Notice onClose={() => setMessage(null)}>
          <p>{message}</p>
          {pushPending > 0 && <ReleaseLink />}
        </Notice>
      )}

      <Tabs items={tabs} value={current} onChange={setTab} />

      {current === "posts" && (
        <div className="space-y-3">
          {counts.needs_image > 0 && filter !== "needs_image" && (
            <div className="flex flex-wrap items-center gap-2 rounded-lg bg-warn-soft px-3 py-2 text-sm text-warn">
              <span className="flex-1">{b.needsImageNote(counts.needs_image)}</span>
              <Button size="sm" onClick={() => pick("needs_image")}>{b.showNeedsImage}</Button>
            </div>
          )}
          <div className="hud-bchips flex flex-wrap items-center gap-1.5">
            {MAIN_FILTERS.map((f) => (
              <FilterChip key={f} label={b.tiles[f]} n={counts[f]} tone={CHIP_TONE[f]} active={filter === f} title={b.tileHint[f]}
                onClick={() => pick(f)} />
            ))}
            {issueChips.length > 0 && <span aria-hidden className="mx-1 h-5 w-px bg-line" />}
            {issueChips.map((f) => (
              <FilterChip key={f} label={b.tiles[f]} n={counts[f]} tone={CHIP_TONE[f]} active={filter === f} title={b.tileHint[f]}
                onClick={() => pick(f)} />
            ))}
          </div>

          <div className="hud-btools flex flex-wrap items-center gap-2">
            <div className="relative w-64">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 size-4 text-muted" />
              <Input value={search} placeholder={b.search} aria-label={b.search} className="pl-8" onChange={(e) => setSearch(e.target.value)} />
            </div>
            <div className="w-36">
              <Select value={sort} aria-label={b.sort.label} onChange={(e) => setSort(e.target.value as BlogSort)}>
                {SORTS.map((k) => <option key={k} value={k}>{b.sort[k]}</option>)}
              </Select>
            </div>
            {(filter !== "all" || search.trim()) && (
              <span className="text-sm text-muted">{b.shown(visible.length)}</span>
            )}
            {filter === "push_pending" && pushPending > 0 && <ReleaseLink />}
            {canPublish && counts.draft > 0 && (
              <div className="ml-auto flex flex-wrap items-center gap-2">
                {selected.size > 0 ? (
                  <>
                    <span className="text-sm font-medium">{b.selected(selected.size)}</span>
                    <Button size="sm" variant="ghost" onClick={() => setSelected(new Set())}>{b.clearSelection}</Button>
                  </>
                ) : (
                  <div className="flex items-center gap-1.5 text-sm text-muted">
                    <span>{b.pickFirst}</span>
                    <Input type="number" min={1} max={200} value={pickN} aria-label={b.pickCount} className="h-8 w-16"
                      onChange={(e) => setPickN(Math.max(1, Math.min(200, Number(e.target.value) || 1)))} />
                    <span>{b.pickSuffix}</span>
                    <Button size="sm" onClick={() => setSelected(new Set(firstDrafts(posts, pickN)))}>{b.pick}</Button>
                  </div>
                )}
                <Button variant="primary" icon={<Rocket className="size-4" />} disabled={!selected.size}
                  onClick={() => setPublishing([...selected])}>
                  {b.publish(selected.size)}
                </Button>
              </div>
            )}
          </div>

          {!posts.length ? (
            <section className="hud-panel"><EmptyState icon={<Newspaper className="size-6" />} title={b.empty} /></section>
          ) : !visible.length ? (
            <section className="hud-panel">
              <EmptyState title={b.emptyFilter}
                action={<Button size="sm" onClick={() => { setFilter("all"); setSearch(""); }}>{b.clearFilter}</Button>} />
            </section>
          ) : (
            // Tablo yalnız süzgeç değişince yeniden kurulur (satır giriş animasyonu); aramada her harfte sökülmez.
            <PostTable key={filter} posts={visible} canPublish={canPublish} selected={selected} onSelect={setSelected} onOpen={setDetail} />
          )}
        </div>
      )}

      {current === "staging" && data.staging && <StagingSection data={data.staging} />}
      {current === "source" && <SourceTab id={id} data={data} />}

      <Dialog open={confirmRecheck} onClose={() => setConfirmRecheck(false)} title={b.recheckTitle}
        footer={
          <>
            <Button variant="ghost" onClick={() => setConfirmRecheck(false)}>{tr.common.cancel}</Button>
            <Button variant="primary" busy={recheck.isPending}
              onClick={() => recheck.mutate(id, { onSuccess: (r) => { setConfirmRecheck(false); setMessage(b.queued(r.queued ?? 0)); } })}>
              {b.recheckAll}
            </Button>
          </>
        }>
        <p className="text-sm">{b.recheckBody(publishedCount)}</p>
      </Dialog>

      {publishing && (
        <PublishDialog projectId={id} slugs={publishing} titles={Object.fromEntries(posts.map((p) => [p.slug, p.title]))}
          onClose={() => setPublishing(null)}
          onDone={(n) => { setPublishing(null); setSelected(new Set()); setMessage(b.publishDone(n)); }} />
      )}
      {detail && (
        <BlogPostDialog projectId={id} slug={detail} onClose={() => setDetail(null)}
          onPublish={canPublish ? () => { setDetail(null); setPublishing([detail]); } : undefined} />
      )}
    </div>
  );
}
