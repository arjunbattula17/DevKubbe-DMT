// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** SEO Çalışmaları HUD parçaları (Faz 66 tasarım dili; yalnız görünüm, veri ve davranış aynı).
 * - Çalışma hattı: Yapılmadı → Planlandı → Sürüyor → Yapıldı. Her durak açık çalışmaların proje hücrelerinin gerçek
 *   sayısı; bant yalnız o aşamada bekleyen hücre varsa akar (iş yoksa durur, kural 6). "Gerekmez" hattın dışında yan kol.
 * - Tamamlanma çekirdeği: yapıldı / yapılması gereken hücre. Yapılması gereken hücre yoksa yüzde yazılmaz ("—").
 * - Yayın yeri telemetrisi: çizelgedeki etkin yayın yeri, doğrulanan ve takipli sayıları; kayıt yoksa sakin.
 * Fikir: bağlantı kurma panolarındaki aşama hattı (bulundu → iletişim → yayında) + HUD telemetri; kod bu proje için
 * yazıldı. Stiller `seowork-hud.css` (`seo-hud-` öneki). */
import type { SeoWorkCounts, SeoWorkLinkCount, SeoWorkStatus } from "@/api/types";
import { tr } from "@/i18n/tr";
import { yuzde } from "@/lib/format";

const t = tr.seoWork;
const h = t.hud;

const STAGES: SeoWorkStatus[] = ["yapilmadi", "planlandi", "suruyor", "yapildi"];

export function SeoWorkPipeline({ counts, links }: {
  /** Açık (arşivlenmemiş) çalışmaların sayıları. */
  counts: SeoWorkCounts[];
  /** Açık çalışmaların proje başına yayın yeri sayıları. */
  links: SeoWorkLinkCount[];
}) {
  const sum = (k: SeoWorkStatus) => counts.reduce((n, c) => n + c[k], 0);
  const applicable = counts.reduce((n, c) => n + c.applicable, 0);
  const done = sum("yapildi");
  const skipped = sum("gerekmez");
  const ratio = applicable > 0 ? done / applicable : null;
  const idle = counts.length === 0;
  const parts = STAGES.map((s) => h.stage(t.statuses[s], sum(s))).join(", ");
  const R = 34;
  const C = 2 * Math.PI * R;

  const active = links.reduce((n, l) => n + l.active, 0);
  const verified = links.reduce((n, l) => n + l.verified, 0);
  const followed = links.reduce((n, l) => n + l.followed, 0);

  return (
    <section className="seo-hud hud-panel" aria-label={h.pipeTitle} data-idle={idle}>
      <div className="seo-hud-main">
        <header className="seo-hud-head">
          <span className="seo-hud-title">{h.pipeTitle}</span>
          <span className="seo-hud-hint">{idle ? h.pipeEmpty : h.pipeHint}</span>
        </header>
        <div className="seo-hud-track" role="img" aria-label={h.pipeLabel(parts)}>
          {STAGES.map((s, i) => {
            const n = sum(s);
            const share = applicable > 0 ? n / applicable : 0;
            return (
              <div key={s} className="seo-hud-seg" style={{ animationDelay: `${i * 70}ms` }}>
                <div className="seo-hud-stage" data-stage={s} data-on={n > 0}>
                  <span className="seo-hud-stage-text">{h.stage(t.statuses[s], n)}</span>
                  <span className="seo-hud-stage-bar" aria-hidden>
                    <i style={{ transform: `scaleX(${share.toFixed(3)})` }} />
                  </span>
                </div>
                {i < STAGES.length - 1 && <i className="seo-hud-belt" data-flow={n > 0} aria-hidden />}
              </div>
            );
          })}
        </div>
        {skipped > 0 && <span className="seo-hud-skip">{h.skipped(skipped)}</span>}
      </div>

      <div className="seo-hud-core" data-measured={ratio !== null} title={ratio === null ? h.coreUnknown : h.coreOf(done, applicable)}>
        <svg viewBox="0 0 84 84" aria-hidden>
          <circle className="seo-hud-core-track" cx={42} cy={42} r={R} />
          {ratio !== null && (
            <circle className="seo-hud-core-arc" cx={42} cy={42} r={R} strokeDasharray={`${(ratio * C).toFixed(2)} ${C.toFixed(2)}`} />
          )}
          <circle className="seo-hud-core-ring" cx={42} cy={42} r={R + 6} />
        </svg>
        <div className="seo-hud-core-text">
          <b className="hud-mono">{ratio === null ? tr.common.dash : yuzde(ratio)}</b>
          <span>{h.coreLabel}</span>
        </div>
      </div>

      <div className="seo-hud-links" data-empty={active === 0}>
        <span className="seo-hud-links-title">{h.linksTitle}</span>
        {active === 0 ? (
          <span className="seo-hud-links-none">{h.linksNone}</span>
        ) : (
          <>
            <span className="seo-hud-links-total hud-mono">{h.linksActive(active)}</span>
            <LinkGauge label={h.verified(verified, active)} value={verified / active} tone="teal" />
            <LinkGauge label={h.followed(followed, active)} value={followed / active} tone="cyan" />
          </>
        )}
      </div>
    </section>
  );
}

function LinkGauge({ label, value, tone }: { label: string; value: number; tone: "teal" | "cyan" }) {
  return (
    <div className="seo-hud-gauge" data-tone={tone}>
      <span>{label}</span>
      <i aria-hidden><b style={{ transform: `scaleX(${Math.min(1, value).toFixed(3)})` }} /></i>
    </div>
  );
}
