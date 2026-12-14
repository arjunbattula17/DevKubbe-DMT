// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Tek yazının tüm analizi: önce sorunlar (kırık/şüpheli bağlantılar, diskte olmayan görseller), sonra kaynak
 * (dosya) ve canlı site yan yana; uzun listeler (iç/gelen bağlantılar, görseller, yayın kaydı) katlanır.
 * Ölçülmemiş değer "—" gösterilir, 0 sayılmaz. Taslak yazı buradan da yayına alınabilir (onay penceresiyle). */
import { ChevronRight, ExternalLink, ImagePlus, Rocket } from "lucide-react";
import { useRef, useState, type ReactNode } from "react";
import { Link } from "react-router";
import { useBlogPost, usePutBlogImage } from "@/api/hooks";
import type { BlogImageInfo } from "@/api/types";
import { Badge, Button, Dialog, ErrorNote } from "@/components/ui";
import { PageFindingsList } from "@/features/findings/PageFindingsList";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { sayi, tarih, tarihSaat } from "@/lib/format";
import { ImageConvertFailure, convertImage, targetMime } from "@/lib/imageConvert";
import { STATE_TONE } from "./blog";
import { DialogSkeleton } from "./parts";

const b = tr.blog;
const d = tr.blog.detail;

function Row({ label, children, bad }: { label: string; children: ReactNode; bad?: boolean }) {
  return (
    <div className="hud-brow flex items-baseline justify-between gap-3 border-b border-line/60 py-1 last:border-0" data-bad={bad || undefined}>
      <span className="text-muted">{label}</span>
      <span className={cn("text-right tabular-nums", bad && "font-semibold text-bad")}>{children}</span>
    </div>
  );
}

function Section({ title, children, tone }: { title: string; children: ReactNode; tone?: "ok" | "bad" | "idle" }) {
  return (
    <section className="hud-bsec rounded-lg border border-line p-3" data-tone={tone}>
      <h3 className="hud-bsec-title mb-1.5 font-semibold"><i aria-hidden className="hud-bsec-dot" />{title}</h3>
      {children}
    </section>
  );
}

/** Katlanır liste: başlıkta öğe sayısı; açılınca kaydırılabilir içerik. */
function Fold({ title, count, children }: { title: string; count: number; children: ReactNode }) {
  return (
    <details className="hud-bfold group rounded-lg border border-line">
      <summary className="flex cursor-pointer list-none items-center gap-2 px-3 py-2 font-medium hover:bg-panel-2">
        <ChevronRight className="size-4 text-muted transition-transform group-open:rotate-90" />
        <span className="flex-1">{title}</span>
        <Badge>{sayi(count)}</Badge>
      </summary>
      <div className="border-t border-line px-3 py-2">{children}</div>
    </details>
  );
}

const IMAGE_TONE = { gerekli: "warn", eklendi: "info", tamam: "ok", bilinmiyor: "neutral" } as const;

/** Faz 70: taslağın kapak görseli. Claude görsel üretmez; görsel burada eklenir (yalnız kapak dosyası, gerekirse
 * paylaşılan kapağın değeri yazılır). Görsel tarayıcıda hedef biçime çevrilir; commit/push kullanıcıdadır. */
function ImageSection({ projectId, slug, image, canAdd }: { projectId: number; slug: string; image: BlogImageInfo; canAdd: boolean }) {
  const put = usePutBlogImage();
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const im = b.image;
  const ext = image.ext ?? ".webp";
  const writable = image.reason !== "yok" || image.cover_file !== null;
  const supported = targetMime(image.ext) !== null;

  const pick = async (file: File | undefined) => {
    if (!file) return;
    setProblem(null);
    setDone(null);
    setBusy(true);
    try {
      const { data } = await convertImage(file, image.ext);
      const out = await put.mutateAsync({ id: projectId, slug, data });
      setDone(im.done(out.path));
    } catch (e) {
      if (e instanceof ImageConvertFailure) {
        setProblem(e.code === "too_big" ? im.tooBig : e.code === "format" ? im.badFormat(ext) : im.unreadable);
      }
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  };

  return (
    <Section title={im.title} tone={image.state === "gerekli" ? "bad" : image.state === "bilinmiyor" ? "idle" : "ok"}>
      <div className="space-y-2 text-sm">
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={IMAGE_TONE[image.state]}>{im.states[image.state]}</Badge>
          {image.reason_tr && <span className="text-muted">{image.reason_tr}</span>}
        </div>
        {image.state === "bilinmiyor" && !image.reason_tr && <p className="text-xs text-muted">{im.unknownHint}</p>}
        {image.cover_file && image.reason !== "paylasilan" && (
          <Row label={im.target}><span className="break-all font-mono text-xs">{image.cover_file}</span></Row>
        )}
        {image.uploaded && (
          <p className="text-xs text-muted">{im.lastUploaded(tarihSaat(image.uploaded.created_at), image.uploaded.created_by)}</p>
        )}
        {!writable && <p className="text-xs text-warn">{im.noTarget}</p>}
        {writable && !supported && <p className="text-xs text-warn">{im.badFormat(ext)}</p>}
        {canAdd && writable && supported && (
          <>
            <p className="text-xs text-muted">{im.hint(ext)}</p>
            <p className="text-xs text-muted">{im.rule}</p>
            <input ref={input} type="file" accept="image/jpeg,image/png,image/webp" className="hidden" aria-label={im.choose}
              onChange={(e) => void pick(e.target.files?.[0])} />
            <Button size="sm" variant={image.state === "gerekli" ? "primary" : "secondary"} icon={<ImagePlus className="size-4" />}
              busy={busy} onClick={() => input.current?.click()}>
              {image.state === "gerekli" ? im.add : im.replace}
            </Button>
            {busy && <p className="text-xs text-muted">{im.preparing}</p>}
          </>
        )}
        {problem && <p className="text-xs text-bad">{problem}</p>}
        {done && <p className="text-xs text-ok">{done}</p>}
        <ErrorNote error={put.error} />
      </div>
    </Section>
  );
}

const n = (v: number | null | undefined) => (v === null || v === undefined ? tr.common.dash : sayi(v));
const yn = (v: boolean | null | undefined) => (v === null || v === undefined ? tr.common.dash : v ? tr.common.yes : tr.common.no);

export function BlogPostDialog({ projectId, slug, onClose, onPublish }: {
  projectId: number; slug: string; onClose: () => void;
  /** Verilirse (site yayına almayı destekliyorsa) taslak yazıda "Yayına al" düğmesi görünür. */
  onPublish?: () => void;
}) {
  const q = useBlogPost(projectId, slug);
  const p = q.data;
  const s = p?.source;
  const live = p?.live;
  const brokenList = p?.analysis.broken_links ?? [];
  const missingFiles = p?.analysis.images_missing_file ?? [];
  const internalOut = (p?.outlinks ?? []).filter((l) => l.internal);

  return (
    <Dialog open wide onClose={onClose} title={p?.title ?? slug}
      footer={
        <>
          <Button variant={onPublish && p?.status === "draft" ? "ghost" : "secondary"} onClick={onClose}>{tr.common.close}</Button>
          {onPublish && p?.status === "draft" && (
            <Button variant="primary" icon={<Rocket className="size-4" />} onClick={onPublish}>{b.publish(1)}</Button>
          )}
        </>
      }>
      {q.isLoading ? <DialogSkeleton /> : !p ? <ErrorNote error={q.error} /> : (
        <div className="hud-bdetail space-y-4 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={STATE_TONE[p.state]}>{b.state[p.state]}</Badge>
            {p.url && (
              <a href={p.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-accent hover:underline">
                {p.url}
                <ExternalLink className="size-3.5" />
              </a>
            )}
            {live && <Link to={`/sayfalar/${live.page_id}`} className="text-xs text-accent hover:underline">{d.openPage}</Link>}
          </div>
          {p.image && p.status === "draft" && (
            <ImageSection projectId={projectId} slug={p.slug} image={p.image} canAdd={!!onPublish} />
          )}
          {p.notes.length > 0 && (
            <ul className="hud-bnotes list-disc space-y-0.5 rounded-lg bg-panel-2 py-2 pl-8 pr-3 text-xs text-muted">{p.notes.map((x) => <li key={x}>{x}</li>)}</ul>
          )}

          {brokenList.length > 0 && (
            <section className="hud-bsec rounded-lg border border-line p-3" data-tone="bad">
              <h3 className="hud-bsec-title mb-2 font-semibold"><i aria-hidden className="hud-bsec-dot" />{d.brokenList}</h3>
              <ul className="hud-bissues space-y-1 text-xs">
                {brokenList.map((x) => (
                  <li key={x.target} className="flex flex-wrap items-center gap-2" data-sev={x.pending ? "pending" : x.certain ? "bad" : "warn"}>
                    {x.pending
                      ? <Badge tone="neutral">{d.pendingBadge}</Badge>
                      : <Badge tone={x.certain ? "bad" : "warn"}>{x.certain ? d.certain : d.suspect}</Badge>}
                    <span className="font-mono">{x.target}</span>
                    <span className="text-muted">{x.pending ? d.pendingReason(x.reason) : x.reason}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}
          {missingFiles.length > 0 && (
            <section className="hud-bsec hud-bmissing rounded-lg border border-line bg-bad-soft p-3" data-tone="bad">
              <h3 className="mb-2 font-semibold text-bad">{d.missingFiles}</h3>
              <ul className="space-y-0.5 font-mono text-xs text-bad">{missingFiles.map((x) => <li key={x}>{x}</li>)}</ul>
            </section>
          )}

          {/* Sayfanın kural bulguları (Bulgular ve Görevler ile aynı kayıt; Genel SEO kopyası gizli). */}
          {live && (
            <section className="hud-bsec rounded-lg border border-line p-3">
              <PageFindingsList pageId={live.page_id} />
            </section>
          )}

          <div className="hud-bpair grid gap-3 md:grid-cols-2">
            <Section title={d.source} tone={s ? "ok" : "idle"}>
              {s ? (
                <div className="text-sm">
                  <Row label={d.file}><span className="font-mono text-xs">{p.source_file ?? tr.common.dash}</span></Row>
                  <Row label={d.publishedAt}>{tarih(p.published_at)}</Row>
                  <Row label={d.updatedAt}>{tarih(p.updated_at)}</Row>
                  <Row label={d.statusChanged}>{tarihSaat(p.status_changed_at)}</Row>
                  <Row label={d.pccPublished}>{tarihSaat(p.published_by_pcc_at)}</Row>
                  <Row label={d.words}>{n(s.word_count)}</Row>
                  <Row label={d.images} bad={s.image_count === 0}>{n(s.image_count)}</Row>
                  <Row label={d.missingAlt} bad={(s.images_missing_alt ?? 0) > 0}>{n(s.images_missing_alt)}</Row>
                  <Row label={d.missingFile} bad={(s.images_missing_file ?? 0) > 0}>{n(s.images_missing_file)}</Row>
                  <Row label={d.cover}>{yn(p.analysis.has_cover)}</Row>
                  <Row label={d.internal}>{n(s.internal_links)}</Row>
                  <Row label={d.external}>{n(s.external_links)}</Row>
                  <Row label={d.broken} bad={(s.broken_links ?? 0) > 0}>{n(s.broken_links)}</Row>
                  <Row label={d.uncertain}>{n(s.broken_uncertain)}</Row>
                  <Row label={d.pending}>{n(s.pending_links)}</Row>
                  <Row label={d.headings}>{n(s.headings)}</Row>
                  <Row label={d.faq}>{yn(s.has_faq)}</Row>
                  <Row label={d.titleLen}>{s.title_len === null ? tr.common.dash : d.chars(s.title_len)}</Row>
                  <Row label={d.descLen}>{s.description_len === null ? tr.common.dash : d.chars(s.description_len)}</Row>
                </div>
              ) : <p className="text-muted">{b.crawlOnlyHint}</p>}
            </Section>
            <Section title={d.live} tone={!live?.last_checked_at || live.status === null ? "idle" : live.status >= 400 ? "bad" : "ok"}>
              {live && live.last_checked_at ? (
                <div className="text-sm">
                  <Row label={d.status} bad={(live.status ?? 0) >= 400}>{live.status ?? tr.common.dash}</Row>
                  <Row label={d.lastChecked}>{tarihSaat(live.last_checked_at)}</Row>
                  <Row label={d.firstSeen}>{tarihSaat(live.first_seen_at)}</Row>
                  <Row label={d.words}>{n(live.word_count)}</Row>
                  <Row label={d.images} bad={live.images === 0}>{n(live.images)}</Row>
                  <Row label={d.missingAlt} bad={(live.images_missing_alt ?? 0) > 0}>{n(live.images_missing_alt)}</Row>
                  <Row label={d.internal}>{n(live.internal_links)}</Row>
                  <Row label={d.external}>{n(live.external_links)}</Row>
                  <Row label={d.broken} bad={(live.broken_links ?? 0) > 0}>{n(live.broken_links)}</Row>
                  <Row label={d.inlinks} bad={live.inlinks === 0}>{n(live.inlinks)}</Row>
                  <Row label={d.headings}>{n(live.headings)}</Row>
                  <Row label={d.sitemap}>{yn(live.in_sitemap)}</Row>
                  <Row label={d.gsc}>{yn(live.in_gsc)}</Row>
                  <Row label={d.noindex} bad={live.noindex}>{yn(live.noindex)}</Row>
                  <Row label={d.datePublished}>{tarih(live.date_published)}</Row>
                  <Row label={d.canonical}><span className="break-all text-xs">{live.canonical ?? tr.common.dash}</span></Row>
                </div>
              ) : <p className="text-muted">{d.notChecked}</p>}
            </Section>
          </div>

          {internalOut.length > 0 && (
            <Fold title={d.outlinks} count={internalOut.length}>
              <ul className="max-h-56 space-y-0.5 overflow-auto text-xs">
                {internalOut.map((l, i) => {
                  const st = l.target_status ?? 0;
                  const bad = l.target_state === "removed" || (st >= 400 && st < 500);   // 5xx geçici: kırık sayılmaz
                  return (
                    <li key={`${l.target_url}-${i}`} className={cn("flex gap-2", bad && "text-bad")}>
                      <span className="w-10 shrink-0 tabular-nums">{l.target_status ?? tr.common.dash}</span>
                      <span className="break-all font-mono">{l.target_url}</span>
                      {l.anchor && <span className="text-muted">{l.anchor}</span>}
                    </li>
                  );
                })}
              </ul>
            </Fold>
          )}
          {p.inlinks.length > 0 && (
            <Fold title={d.inlinksList} count={p.inlinks.length}>
              <ul className="max-h-40 space-y-0.5 overflow-auto font-mono text-xs">{p.inlinks.map((l, i) => <li key={`${l.url}-${i}`}>{l.url}</li>)}</ul>
            </Fold>
          )}
          {p.images.length > 0 && (
            <Fold title={d.imagesList} count={p.images.length}>
              <ul className="max-h-40 space-y-0.5 overflow-auto text-xs">
                {p.images.map((im) => (
                  <li key={im.url} className="flex gap-2">
                    <span className="break-all font-mono">{im.url}</span>
                    <span className={im.alt ? "text-muted" : "text-warn"}>{im.alt || d.noAlt}</span>
                  </li>
                ))}
              </ul>
            </Fold>
          )}
          {p.publish_log.length > 0 && (
            <Fold title={d.log} count={p.publish_log.length}>
              <ul className="space-y-0.5 text-xs">{p.publish_log.map((l) => <li key={l.created_at}>{`${tarihSaat(l.created_at)} · ${l.actor}`}</li>)}</ul>
            </Fold>
          )}
        </div>
      )}
    </Dialog>
  );
}
