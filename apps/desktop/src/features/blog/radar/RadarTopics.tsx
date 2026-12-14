// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Gündem Radarı konuları (Faz 69): süzgeçler, konu listesi ve ayrıntı penceresi (haberler + site önerileri). */
import { ExternalLink, EyeOff, Link2, PenLine, Radar as RadarIcon, Undo2, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router";
import {
  type RadarFilter, useBlogPosts, useDismissRadarTopic, useLinkRadarPost, useRadarTopic, useRadarTopics,
  useSetRadarStatus, useStartRadarArticle, useUnlinkRadarPost,
} from "@/api/hooks";
import type { RadarMatch, RadarOverview, RadarPost, RadarStatus, RadarTopic } from "@/api/types";
import { Badge, Button, Dialog, EmptyState, ErrorNote, Input, Select, Spinner, Textarea, type Tone } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { once, tarihSaat } from "@/lib/format";

const r = tr.radar;
const PAGE = 50;

export function relevanceTone(n: number | null): Tone {
  if (n === null) return "neutral";
  if (n >= 80) return "bad";
  if (n >= 60) return "warn";
  if (n >= 40) return "info";
  return "neutral";
}

export function statusTone(s: RadarStatus): Tone {
  switch (s) {
    case "yeni": return "accent";
    case "izleniyor": return "info";
    case "yaziliyor": return "warn";
    case "taslak": return "side";
    case "yayinda": return "ok";
    default: return "neutral";
  }
}

/** Önem puanı rozeti: değerlendirilmemiş konu "düşük" gösterilmez (kural 6). */
export function RelevanceBadge({ topic }: { topic: Pick<RadarTopic, "relevance" | "eval_state"> }) {
  if (topic.relevance === null) {
    return <Badge tone={topic.eval_state === "hata" ? "bad" : "neutral"}>{topic.eval_state === "hata" ? r.topic.evalError : r.topic.unevaluated}</Badge>;
  }
  return <Badge tone={relevanceTone(topic.relevance)} title={r.topic.relevanceTitle}>{r.topic.relevance(topic.relevance)}</Badge>;
}

/** Türkçe başlığı henüz yazılmamış yabancı dildeki konu: başlığın dili ve ne zaman Türkçeleşeceği. */
function ForeignTitleBadge({ topic }: { topic: RadarTopic }) {
  const lang = topic.title_lang;
  if (!lang || lang === "tr") return null;
  return <Badge tone="warn" title={r.topic.foreignTitleHint}>{r.topic.foreignTitle(r.topic.langs[lang] ?? lang)}</Badge>;
}

/** Faz 70: konuyu listeden kaldırır / geri alır. Silinmez; kaldırılan konu Claude değerlendirmesine girmez. */
function DismissButton({ topic, size = "sm" }: { topic: RadarTopic; size?: "sm" | "md" }) {
  const can = useCan();
  const dismiss = useDismissRadarTopic();
  if (!can.edit) return null;
  const off = !!topic.dismissed_at;
  // Hata düğmenin yanında gösterilir: eskiden sessiz kalıyordu (eski sunucu 404 dönünce hiçbir şey olmuyor sanılıyordu).
  return (
    <span className="flex flex-col items-end gap-1">
      <Button size={size} variant="ghost" busy={dismiss.isPending} title={off ? undefined : r.topic.dismissHint}
        icon={off ? <Undo2 className="size-4" /> : <EyeOff className="size-4" />}
        onClick={() => dismiss.mutate({ topicId: topic.id, dismissed: !off })}>
        {off ? r.topic.restore : r.topic.dismiss}
      </Button>
      {dismiss.error && <span role="alert" className="max-w-72 text-right text-xs text-bad">{dismiss.error.message}</span>}
    </span>
  );
}

/** Faz 72: yalnız güncel değerlendirmede yeni yazı önerilen, uygunluğu yüksek ve açık eşleşmede gösterilir. */
function WriteNewBadge() {
  return (
    <Badge tone="ok" title={r.topic.writeNewHint}>
      <PenLine className="mr-1 inline size-3.5" />{r.topic.writeNew}
    </Badge>
  );
}

export function TopicCard({ topic, projectId, onOpen }: { topic: RadarTopic; projectId: number | null; onOpen: (id: number) => void }) {
  const matches = projectId === null ? topic.projects : topic.projects.filter((p) => p.project_id === projectId);
  const writeNew = matches.some((m) => m.write_new);
  return (
    <li className="rdr-topic">
      <button type="button" className="rdr-topic-main" onClick={() => onOpen(topic.id)}>
        <span className="rdr-topic-title">{topic.title}</span>
        <span className="rdr-topic-meta">
          <span className="text-caption text-muted">{r.topic.number(topic.id)}</span>
          {writeNew && <WriteNewBadge />}
          <RelevanceBadge topic={topic} />
          {topic.urgency_tr && <Badge tone={topic.urgency === "son_dakika" ? "bad" : "neutral"}>{topic.urgency_tr}</Badge>}
          {topic.category_tr && <Badge>{topic.category_tr}</Badge>}
          {topic.official && <Badge tone="accent">{r.topic.official}</Badge>}
          <ForeignTitleBadge topic={topic} />
          <span className="text-caption text-muted">
            {r.topic.items(topic.item_count)}{r.sep}{r.topic.sources(topic.source_count)}{r.sep}{r.topic.firstSeen(once(topic.first_seen_at))}
          </span>
        </span>
        {topic.summary_tr && <span className="rdr-topic-summary">{topic.summary_tr}</span>}
        {topic.dismissed_at && (
          <span className="text-caption text-muted">{r.topic.dismissedAt(once(topic.dismissed_at), topic.dismissed_by ?? null)}</span>
        )}
      </button>
      <div className="flex flex-wrap items-center justify-between gap-2">
        {matches.length > 0 ? (
          <ul className="rdr-topic-sites">
            {matches.map((m) => (
              <li key={m.project_id} className="flex items-center gap-1">
                <Badge tone={m.write_new ? "ok" : statusTone(m.status)}
                  title={m.posts?.length ? m.posts.map((p) => p.title ?? p.slug).join("\n") : m.title_suggestion ?? undefined}>
                  {m.project_name}{r.sep}{m.status_tr}{m.fit !== null && `${r.sep}${r.topic.fit(m.fit)}`}
                </Badge>
                {m.image_state && m.image_state !== "tamam" && (
                  <Badge tone={m.image_state === "gerekli" ? "warn" : "info"}>{r.detail.image[m.image_state]}</Badge>
                )}
              </li>
            ))}
          </ul>
        ) : <span />}
        <DismissButton topic={topic} />
      </div>
    </li>
  );
}

// Sayısı süzgeçte yazan seçenekler (Yazıldı, Yeni makale yazılabilir, Listeden kaldırılanlar) tüm zamanları sayar;
// dönem süzgeci açık kalırsa "Yazıldı (2)" seçilip boş liste görünür.
const ALL_TIME_STATUSES = new Set<string>(["yazildi", "yazilabilir", "kaldirildi"]);

export function TopicList({ overview, projects }: { overview: RadarOverview | undefined; projects: { id: number; name: string }[] }) {
  const [f, setF] = useState<RadarFilter>({ projectId: null, status: "acik", days: 7, minRelevance: null, q: "", offset: 0 });
  const [q, setQ] = useState("");
  const [limit, setLimit] = useState(PAGE);
  const [openId, setOpenId] = useState<number | null>(null);
  const list = useRadarTopics(f, limit);

  // Arama kutusu yazarken her harfte istek atmaz.
  useEffect(() => {
    const t = window.setTimeout(() => setF((p) => (p.q === q ? p : { ...p, q })), 350);
    return () => window.clearTimeout(t);
  }, [q]);

  const set = (patch: Partial<RadarFilter>) => {
    setLimit(PAGE);
    setF((p) => ({ ...p, ...patch, offset: 0 }));
  };
  const items = list.data?.items ?? [];

  return (
    <div className="space-y-3">
      <div className="rdr-filters">
        <Select aria-label={r.filters.project} value={f.projectId ?? ""} onChange={(e) => set({ projectId: e.target.value ? Number(e.target.value) : null })}>
          <option value="">{r.filters.allProjects}</option>
          {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </Select>
        <Select aria-label={r.filters.status} value={f.status} onChange={(e) => {
          const status = e.target.value as RadarFilter["status"];
          set(ALL_TIME_STATUSES.has(status) ? { status, days: null } : { status });
        }}>
          <option value="acik">{r.filters.open}</option>
          {overview?.counts.written !== undefined && (
            <option value="yazildi">{r.filters.written}{` (${overview.counts.written})`}</option>
          )}
          {overview?.counts.write_new !== undefined && (
            <option value="yazilabilir">{r.filters.writeNew}{` (${overview.counts.write_new})`}</option>
          )}
          <option value="">{r.filters.allStatuses}</option>
          {(overview?.statuses ?? []).map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}
          <option value="kaldirildi">{r.filters.dismissed}{overview?.counts.dismissed ? ` (${overview.counts.dismissed})` : ""}</option>
        </Select>
        <Select aria-label={r.filters.period} value={String(f.days ?? 0)} onChange={(e) => set({ days: Number(e.target.value) || null })}>
          {Object.entries(r.filters.periods).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
        </Select>
        <Select aria-label={r.filters.relevance} value={f.minRelevance ?? ""} onChange={(e) => set({ minRelevance: e.target.value ? Number(e.target.value) : null })}>
          <option value="">{r.filters.relevanceAny}</option>
          {[80, 60, 40].map((n) => <option key={n} value={n}>{r.filters.relevanceMin(n)}</option>)}
        </Select>
        <Input className="rdr-search" placeholder={r.filters.search} aria-label={r.filters.search} value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      <ErrorNote error={list.error} />
      {list.isLoading ? <Spinner /> : items.length === 0 ? (
        <EmptyState icon={<RadarIcon className="size-6" />} title={r.topic.empty} hint={r.topic.emptyHint} />
      ) : (
        <>
          <ul className="rdr-topics">
            {items.map((t) => <TopicCard key={t.id} topic={t} projectId={f.projectId} onOpen={setOpenId} />)}
          </ul>
          {(list.data?.total ?? 0) > items.length && (
            <div className="flex justify-center">
              <Button size="sm" busy={list.isFetching} onClick={() => setLimit((n) => n + PAGE)}>{r.topic.more}</Button>
            </div>
          )}
        </>
      )}
      <TopicDialog id={openId} onClose={() => setOpenId(null)} />
    </div>
  );
}

export function TopicDialog({ id, onClose }: { id: number | null; onClose: () => void }) {
  const topic = useRadarTopic(id);
  const t = topic.data;
  return (
    <Dialog open={id !== null} onClose={onClose} wide title={t?.title ?? r.topic.details}
      footer={<>{t && <DismissButton topic={t} size="md" />}<Button variant="ghost" onClick={onClose}>{r.detail.close}</Button></>}>
      <ErrorNote error={topic.error} />
      {topic.isLoading || !t ? <Spinner /> : (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-caption text-muted">{r.topic.number(t.id)}</span>
            <RelevanceBadge topic={t} />
            {t.urgency_tr && <Badge tone={t.urgency === "son_dakika" ? "bad" : "neutral"}>{t.urgency_tr}</Badge>}
            {t.category_tr && <Badge>{t.category_tr}</Badge>}
            {t.official && <Badge tone="accent">{r.topic.official}</Badge>}
            <ForeignTitleBadge topic={t} />
            <span className="text-caption text-muted">{r.topic.firstSeen(tarihSaat(t.first_seen_at))}</span>
          </div>
          {t.dismissed_at && <p className="text-caption text-warn">{r.topic.dismissedAt(tarihSaat(t.dismissed_at), t.dismissed_by ?? null)}</p>}
          {t.title_original && <p className="text-caption text-muted">{r.detail.originalTitle(t.title_original)}</p>}
          {t.eval_error && <p className="text-xs text-bad">{r.detail.evalError(t.eval_error)}</p>}
          {t.summary_tr && (
            <section>
              <h3 className="rdr-h3">{r.detail.summary}</h3>
              <p className="text-sm">{t.summary_tr}</p>
            </section>
          )}
          <section>
            <h3 className="rdr-h3">{r.detail.suggestions}</h3>
            <div className="space-y-3">
              {t.projects.map((m) => <MatchPanel key={m.project_id} topic={t} match={m} />)}
            </div>
          </section>
          <section>
            <h3 className="rdr-h3">{r.detail.news}</h3>
            <ul className="space-y-1.5">
              {(t.items ?? []).map((it) => (
                <li key={it.id} className="text-sm">
                  <a href={it.url} target="_blank" rel="noreferrer" className="inline-flex items-start gap-1 text-accent hover:underline">
                    <ExternalLink className="mt-0.5 size-3.5 shrink-0" />
                    <span>{it.title}</span>
                  </a>
                  <span className="block text-caption text-muted">
                    {it.publisher ?? it.source_name}{it.official && `${r.sep}${r.topic.official}`}{r.sep}{tarihSaat(it.published_at ?? it.fetched_at)}
                  </span>
                </li>
              ))}
            </ul>
          </section>
        </div>
      )}
    </Dialog>
  );
}

function MatchPanel({ topic, match: m }: { topic: RadarTopic; match: RadarMatch }) {
  const can = useCan();
  const setStatus = useSetRadarStatus();
  const start = useStartRadarArticle();
  const [linking, setLinking] = useState(false);
  const [note, setNote] = useState(m.note ?? "");
  const [msg, setMsg] = useState<string | null>(null);
  useEffect(() => setNote(m.note ?? ""), [m.note]);

  const change = (status: RadarStatus) => setStatus.mutate({ topicId: topic.id, projectId: m.project_id, status });
  const write = () =>
    start.mutate({ topicId: topic.id, projectId: m.project_id }, {
      onSuccess: (res) => setMsg(res.run_id !== null ? r.detail.started(res.run_id) : res.skipped_tr),
    });
  const open = m.status === "yeni" || m.status === "izleniyor";

  return (
    <div className="rdr-match">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <strong className="text-sm">{m.project_name}</strong>
          {m.write_new && <WriteNewBadge />}
          <Badge tone={statusTone(m.status)}>{m.status_tr}</Badge>
          {m.fit !== null && <Badge tone={relevanceTone(m.fit)}>{r.topic.fit(m.fit)}</Badge>}
          {m.action_tr && <Badge>{m.action_tr}</Badge>}
        </div>
        {can.edit && (
          <div className="flex flex-wrap gap-1.5">
            {open && (
              <Button size="sm" variant="primary" busy={start.isPending} onClick={write} title={r.detail.writeHint}>
                {m.action === "guncelle" ? r.detail.update : r.detail.write}
              </Button>
            )}
            {m.status === "yeni" && <Button size="sm" busy={setStatus.isPending} onClick={() => change("izleniyor")}>{r.detail.watch}</Button>}
            {open && <Button size="sm" variant="ghost" busy={setStatus.isPending} onClick={() => change("yoksayildi")}>{r.detail.ignore}</Button>}
            {m.status === "taslak" && <Button size="sm" busy={setStatus.isPending} onClick={() => change("yayinda")}>{r.detail.markPublished}</Button>}
            {(m.status === "yoksayildi" || m.status === "yayinda" || m.status === "taslak") && (
              <Button size="sm" variant="ghost" busy={setStatus.isPending} onClick={() => change("yeni")}>{r.detail.reopen}</Button>
            )}
            {m.posts !== undefined && m.status !== "yaziliyor" && !linking && (
              <Button size="sm" variant="ghost" icon={<Link2 className="size-4" />} title={r.detail.linkHint} onClick={() => setLinking(true)}>{r.detail.link}</Button>
            )}
          </div>
        )}
      </div>
      {m.title_suggestion === null && m.angle_tr === null ? (
        <p className="mt-2 text-xs text-muted">{r.detail.noSuggestion}</p>
      ) : (
        <dl className="rdr-dl">
          {m.title_suggestion && <><dt>{r.detail.titleSuggestion}</dt><dd>{m.title_suggestion}</dd></>}
          {m.keyword && <><dt>{r.detail.keyword}</dt><dd>{m.keyword}</dd></>}
          {m.angle_tr && <><dt>{r.detail.angle}</dt><dd>{m.angle_tr}</dd></>}
          {m.outline.length > 0 && (
            <><dt>{r.detail.outline}</dt><dd><ul className="list-disc pl-4">{m.outline.map((o) => <li key={o}>{o}</li>)}</ul></dd></>
          )}
          {m.existing_url && (
            <><dt>{r.detail.existing}</dt><dd><a href={m.existing_url} target="_blank" rel="noreferrer" className="text-accent hover:underline">{m.existing_title ?? m.existing_url}</a></dd></>
          )}
        </dl>
      )}
      {m.matched.length > 0 && <p className="mt-1 text-caption text-muted">{r.detail.matched}{r.colon}{m.matched.join(", ")}</p>}
      {m.posts === undefined
        ? m.post_slug && <p className="mt-1 text-caption text-info">{r.detail.postSlug(m.post_slug)}</p>
        : m.posts.length > 0 && <PostList topicId={topic.id} projectId={m.project_id} posts={m.posts} />}
      {linking && (
        <LinkPostForm topicId={topic.id} projectId={m.project_id} defaultKind={m.action === "guncelle" ? "guncelleme" : "yeni"}
          onDone={() => setLinking(false)} />
      )}
      {m.posts !== undefined && m.posts.length === 0 && (m.status === "yeni" || m.status === "izleniyor") && (
        <p className="mt-1 text-caption text-muted">{r.detail.postsFileHint(topic.id)}</p>
      )}
      {m.image_state && (
        <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
          <Badge tone={m.image_state === "gerekli" ? "warn" : m.image_state === "eklendi" ? "info" : "ok"}>{r.detail.image[m.image_state]}</Badge>
          {m.image_state === "gerekli" && <span className="text-muted">{m.post_slug ? r.detail.imageHint : r.detail.imagePendingHint}</span>}
          <Link to={`/blog?site=${m.project_id}`} className="text-accent hover:underline">{r.detail.openInBlog}</Link>
        </div>
      )}
      {msg && <p className="mt-1 text-xs text-info" role="status">{msg}</p>}
      <ErrorNote error={setStatus.error ?? start.error} />
      {can.edit && m.status !== "yaziliyor" && (
        <div className="mt-2 flex items-end gap-2">
          <Textarea className="min-h-0 flex-1" rows={1} aria-label={r.detail.note} placeholder={r.detail.notePlaceholder} value={note} onChange={(e) => setNote(e.target.value)} />
          <Button size="sm" disabled={note === (m.note ?? "")} busy={setStatus.isPending}
            onClick={() => setStatus.mutate({ topicId: topic.id, projectId: m.project_id, status: m.status, note })}>{r.detail.saveNote}</Button>
        </div>
      )}
    </div>
  );
}

/** Faz 75: konu için yazılan/güncellenen yazılar (Blog Merkezi durumu ve bağlantının kaynağıyla). */
function PostList({ topicId, projectId, posts }: { topicId: number; projectId: number; posts: RadarPost[] }) {
  const can = useCan();
  const unlink = useUnlinkRadarPost();
  return (
    <div className="mt-2">
      <h4 className="text-xs font-semibold">{r.detail.posts}</h4>
      <ul className="mt-1 space-y-1">
        {posts.map((p) => (
          <li key={p.slug} className="flex flex-wrap items-center gap-1.5 text-sm">
            {p.url ? (
              <a href={p.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-accent hover:underline">
                <ExternalLink className="size-3.5 shrink-0" />{p.title ?? p.slug}
              </a>
            ) : <span>{p.title ?? p.slug}</span>}
            <Badge>{p.kind_tr}</Badge>
            {p.post_status === null
              ? <Badge tone="warn" title={r.detail.postMissingHint}>{r.detail.postStatus.missing}</Badge>
              : <Badge tone={p.post_status === "published" ? "ok" : "side"}>{r.detail.postStatus[p.post_status]}</Badge>}
            <span className="text-caption text-muted">{r.detail.postMeta(p.source_tr, p.linked_by, once(p.linked_at))}</span>
            {can.edit && (
              <Button size="sm" variant="ghost" icon={<X className="size-3.5" />} title={r.detail.unlinkHint} busy={unlink.isPending}
                onClick={() => unlink.mutate({ topicId, projectId, slug: p.slug })}>{r.detail.unlink}</Button>
            )}
          </li>
        ))}
      </ul>
      <ErrorNote error={unlink.error} />
    </div>
  );
}

/** Faz 75: "Yazıyı bağla" — sitenin Blog Merkezi yazılarından seçilir (yeni görülen üstte). */
function LinkPostForm({ topicId, projectId, defaultKind, onDone }: {
  topicId: number; projectId: number; defaultKind: "yeni" | "guncelleme"; onDone: () => void;
}) {
  const list = useBlogPosts(projectId);
  const link = useLinkRadarPost();
  const [q, setQ] = useState("");
  const [slug, setSlug] = useState("");
  const [kind, setKind] = useState(defaultKind);
  const options = useMemo(() => {
    const needle = q.trim().toLocaleLowerCase("tr");
    return (list.data?.posts ?? [])
      .filter((p) => !p.removed_at && (!needle || `${p.title} ${p.slug}`.toLocaleLowerCase("tr").includes(needle)))
      .sort((a, b) => (b.first_seen_at ?? "").localeCompare(a.first_seen_at ?? ""))
      .slice(0, 200);
  }, [list.data, q]);
  return (
    <div className="mt-2 space-y-2 rounded border border-line p-2">
      <p className="text-caption text-muted">{r.detail.linkHint}</p>
      {list.isLoading ? <Spinner /> : (list.data?.posts.length ?? 0) === 0 ? (
        <p className="text-xs text-muted">{r.detail.linkEmpty}</p>
      ) : (
        <div className="flex flex-wrap items-end gap-2">
          <Input className="w-48" placeholder={r.detail.linkSearch} aria-label={r.detail.linkSearch} value={q} onChange={(e) => setQ(e.target.value)} />
          <Select className="min-w-64 flex-1" aria-label={r.detail.linkPost} value={slug} onChange={(e) => setSlug(e.target.value)}>
            <option value="">{r.detail.linkChoose}</option>
            {options.map((p) => <option key={p.slug} value={p.slug}>{`${p.title}${r.sep}${p.slug}`}</option>)}
          </Select>
          <Select aria-label={r.detail.linkKind} value={kind} onChange={(e) => setKind(e.target.value as "yeni" | "guncelleme")}>
            <option value="yeni">{r.detail.linkKinds.yeni}</option>
            <option value="guncelleme">{r.detail.linkKinds.guncelleme}</option>
          </Select>
          <Button size="sm" variant="primary" disabled={!slug} busy={link.isPending}
            onClick={() => link.mutate({ topicId, projectId, slug, kind }, { onSuccess: onDone })}>{r.detail.linkSave}</Button>
          <Button size="sm" variant="ghost" onClick={onDone}>{r.detail.linkCancel}</Button>
        </div>
      )}
      <ErrorNote error={list.error ?? link.error} />
    </div>
  );
}
