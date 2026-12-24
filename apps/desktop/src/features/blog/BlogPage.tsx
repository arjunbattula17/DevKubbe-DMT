// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Blog Merkezi: tüm sitelerin blog yazıları tek ekranda. Üstte tüm sitelerin özeti (Faz 66: yayın hattı), solda
 * siteler, sağda seçilen sitenin yazıları. Girişte tüm sitelerin kaynakları (repo dosyaları) yeniden okunur ve
 * canlıda kontrol gereken yazılar için tarama işi kuyruğa alınır. Taslaklar onay penceresiyle yalnız yerel dosyada
 * yayına alınır; push Yayın Merkezi'nden yapılır. */
import { Newspaper, Radar } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { useBlogOverview, useBlogRefresh, useBlogRefreshAll } from "@/api/hooks";
import { QueryFreshness } from "@/components/Freshness";
import { EmptyState, ErrorNote } from "@/components/ui";
import { HudBackdrop } from "@/components/HudBackdrop";
import { useCan } from "@/features/auth/context";
import { PageHelp } from "@/features/onboarding/PageHelp";
import { tr } from "@/i18n/tr";
import { totals } from "./blog";
import { BlogPipeline } from "./BlogPipeline";
import { SiteSkeleton, SummarySkeleton } from "./parts";
import { SiteList } from "./SiteList";
import { SiteView } from "./SiteView";
import "./blog-hud.css";

const b = tr.blog;
const h = tr.blog.hud;

export function BlogPage() {
  const ov = useBlogOverview();
  const refreshAll = useBlogRefreshAll();
  const refreshOne = useBlogRefresh();
  const can = useCan();
  const [params, setParams] = useSearchParams();
  const started = useRef(false);
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const [checkingPicked, setCheckingPicked] = useState(false);
  const [pickedMessage, setPickedMessage] = useState<string | null>(null);
  const [pickedError, setPickedError] = useState<Error | null>(null);

  // Her girişte: tüm sitelerin kaynakları yeniden okunur, gereken yazılar canlı kontrole alınır (sunucuda ana dalın
  // kopyasından, Faz 67). İzleyici değiştiremez: yalnız son okunan hâli görür.
  useEffect(() => {
    if (started.current || !can.edit) return;
    started.current = true;
    refreshAll.mutate(undefined);
  }, [refreshAll, can.edit]);

  const rows = useMemo(() => ov.data ?? [], [ov.data]);
  const t = useMemo(() => totals(rows), [rows]);
  const staging = useMemo(() => rows.reduce((s, r) => s + (r.staging?.all ?? 0), 0), [rows]);
  const stagingSites = rows.filter((r) => r.staging).length;
  const fromUrl = Number(params.get("site")) || null;
  const siteId = fromUrl ?? rows.find((x) => x.counts.all > 0 && x.can_publish)?.project_id ?? rows[0]?.project_id ?? null;

  const togglePicked = (id: number, v: boolean) => {
    const next = new Set(picked);
    if (v) next.add(id);
    else next.delete(id);
    setPicked(next);
  };

  // Her site ayrı denenir: biri hata verince kalanlar atlanmaz; başarılılar seçimden çıkar, hatalılar seçili kalır.
  const checkPicked = async () => {
    setCheckingPicked(true);
    setPickedMessage(null);
    setPickedError(null);
    const ok: number[] = [];
    const failed: number[] = [];
    let detail = "";
    try {
      for (const id of picked) {
        try {
          await refreshOne.mutateAsync(id);
          ok.push(id);
        } catch (e) {
          failed.push(id);
          detail = e instanceof Error ? e.message : tr.errors.generic;
        }
      }
      if (ok.length) setPickedMessage(b.sitesQueued(ok.length));
      if (failed.length) setPickedError(new Error(b.sitesFailed(failed.length, detail)));
      setPicked(new Set(failed));
    } finally {
      setCheckingPicked(false);
    }
  };

  return (
    <div className="hud-page dark hud-blog">
      <div className="hud-fx-scan" aria-hidden />
      <HudBackdrop />
      <h1 className="sr-only">{b.title}</h1>
      <header className="hud-panel hud-page-top">
        <div className="hud-brand" title={b.subtitle}>
          <span className="hud-glyph" aria-hidden>{tr.hud.glyph}</span>
          <span>{h.brand}</span>
          <em>{h.brandSub}</em>
        </div>
        <PageHelp extra={b.subtitle} />
        <div className="hud-status">
          <Link to="/gundem" className="hud-pill hud-mono" title={tr.radar.subtitle}><Radar aria-hidden className="size-3.5" />{tr.radar.openRadar}</Link>
          {refreshAll.isPending ? (
            <span className="hud-pill hud-mono" data-tone="warn" title={b.loadingSources}><i aria-hidden className="hud-dot" />{h.loading}</span>
          ) : <span className="hud-fresh"><QueryFreshness queryKeys={[["blog"]]} /></span>}
        </div>
      </header>
      <div className="hud-blog-errors"><ErrorNote error={ov.error ?? refreshAll.error ?? pickedError ?? refreshOne.error} /></div>

      {ov.isLoading ? <div className="mt-3"><SummarySkeleton /></div> : rows.length > 0 && (
        <BlogPipeline t={t} staging={staging} stagingSites={stagingSites} />
      )}

      {!ov.isLoading && !rows.length ? (
        !ov.error && <section className="hud-panel mt-3"><EmptyState icon={<Newspaper className="size-6" />} title={b.noSites} /></section>
      ) : (
        <div className="hud-page-grid hud-blog-grid">
          <SiteList rows={rows} loading={ov.isLoading} activeId={siteId} picked={picked} canPick={can.edit}
            onOpen={(id) => setParams({ site: String(id) })} onPick={togglePicked} onClearPicked={() => setPicked(new Set())}
            onCheckPicked={checkPicked} checking={checkingPicked} message={pickedMessage} onCloseMessage={() => setPickedMessage(null)} />
          <div className="hud-page-body">{siteId !== null ? <SiteView key={siteId} id={siteId} /> : ov.isLoading && <SiteSkeleton />}</div>
        </div>
      )}
    </div>
  );
}
