// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** HUD sayfa zemini (Faz 66): ana sayfanın sahne havası iç sayfalarda — perspektif zemin ızgarası (yavaşça akar),
 * sağ üstte radar halkaları ve dönen tarama, köşelerde yumuşak ışıma. Yalnız süs: veri göstermez, tıklanmaz,
 * ekran okuyucuya kapalı. Animasyonlar yalnız transform (GPU katmanı, yeniden boyama yok); azaltılmış harekette durur.
 * Uçuşan nokta yok (kullanıcı ana sayfada kaldırttı). Stiller `hud-skin.css`. */
export function HudBackdrop() {
  return (
    <div className="hud-backdrop" aria-hidden>
      <div className="hud-backdrop-glow" />
      <div className="hud-backdrop-radar">
        <i className="hud-backdrop-sweep" />
      </div>
      <div className="hud-backdrop-floor">
        <i />
      </div>
    </div>
  );
}
