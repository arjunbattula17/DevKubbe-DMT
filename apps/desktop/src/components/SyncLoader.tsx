// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Bekleme animasyonu (Faz 66): dosya aktarımı, güncelleme, yedek ve veri yüklenirken klasik dönen simge ya da boş ekran
 * yerine. Soldaki belgeler piksel karelere ayrılıp noktalı yollardan buluta akar, bulutta veri ızgarası yanıp söner,
 * kareler sağdaki bilgisayara iner ve orada belgeler birer birer belirir; tur bitince onay işareti.
 * Görsel fikir: limot.dev "Cloud Sync" efekti — çizim ve hareket burada yeniden yazıldı (kodu kopyalanmadı).
 *
 * Canvas 2B, çizgi rengi kapsayıcının `color`'ı, vurgu rengi `--sync-accent` (yoksa tema vurgusu). Hareket
 * azaltılmışsa tek kare çizilir. Canvas olmayan ortamda (testler) yalnız yazı görünür.
 */
import { useEffect, useRef, type ReactNode } from "react";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { useMotion } from "@/lib/motion";

const W = 600;
const H = 340;
const CYCLE = 6.5; // saniye: bir tam aktarım turu

type Pt = readonly [number, number];
const quad = (a: Pt, c: Pt, b: Pt, t: number): Pt => {
  const u = 1 - t;
  return [u * u * a[0] + 2 * u * t * c[0] + t * t * b[0], u * u * a[1] + 2 * u * t * c[1] + t * t * b[1]];
};

// Yollar: belge yığını → bulut (sol), bulut → bilgisayar (sağ). İkişer paralel şerit.
const LEFT: [Pt, Pt, Pt] = [[122, 182], [150, 112], [238, 118]];
const RIGHT: [Pt, Pt, Pt] = [[366, 128], [440, 132], [478, 196]];
const SWIRL = (t: number, lane: number): Pt => [252 + t * 112, 104 + Math.sin(t * Math.PI * 3 + lane) * 9 - lane * 6];

function canvasSupported(): boolean {
  return typeof window !== "undefined" && typeof window.CanvasRenderingContext2D !== "undefined" && !/jsdom/i.test(navigator.userAgent);
}

function hash(n: number): number {
  const x = Math.sin(n * 127.1) * 43758.5453;
  return x - Math.floor(x);
}

function doc(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number) {
  const f = w * 0.28;
  ctx.beginPath();
  ctx.moveTo(x, y);
  ctx.lineTo(x + w - f, y);
  ctx.lineTo(x + w, y + f);
  ctx.lineTo(x + w, y + h);
  ctx.lineTo(x, y + h);
  ctx.closePath();
  ctx.moveTo(x + w - f, y);
  ctx.lineTo(x + w - f, y + f);
  ctx.lineTo(x + w, y + f);
  for (let i = 0; i < 4; i++) {
    const ly = y + h * (0.42 + i * 0.13);
    ctx.moveTo(x + w * 0.2, ly);
    ctx.lineTo(x + w * (i === 3 ? 0.55 : 0.8), ly);
  }
  ctx.stroke();
}

function cloud(ctx: CanvasRenderingContext2D, s: number) {
  // Dört tümsekli bulut ana hattı (yaylar uç uca); s: dış kopya için büyütme.
  ctx.save();
  ctx.translate(300, 100);
  ctx.scale(s, s);
  ctx.translate(-300, -100);
  ctx.beginPath();
  ctx.moveTo(232, 130);
  ctx.lineTo(378, 130);
  ctx.arc(378, 106, 24, Math.PI / 2, -1.9, true);
  ctx.arc(330, 80, 36, 0.075, -2.6, true);
  ctx.arc(275, 88, 30, -0.844, -3.6, true);
  ctx.arc(232, 110, 20, -0.51, -Math.PI * 1.5, true);
  ctx.closePath();
  ctx.stroke();
  ctx.restore();
}

function laptop(ctx: CanvasRenderingContext2D) {
  ctx.beginPath();
  ctx.roundRect(462, 168, 118, 80, 4);
  ctx.moveTo(450, 254);
  ctx.lineTo(592, 254);
  ctx.lineTo(584, 260);
  ctx.lineTo(458, 260);
  ctx.closePath();
  ctx.stroke();
}

function draw(ctx: CanvasRenderingContext2D, t: number, line: string, accent: string) {
  ctx.clearRect(0, 0, W, H);
  ctx.lineWidth = 1.2;
  ctx.lineJoin = "round";
  ctx.lineCap = "round";
  const phase = (t % CYCLE) / CYCLE;

  // Noktalı yollar (soluk)
  ctx.strokeStyle = line;
  ctx.globalAlpha = 0.25;
  ctx.setLineDash([1.5, 5]);
  for (const [a, c, b] of [LEFT, RIGHT]) {
    for (const off of [0, 9]) {
      ctx.beginPath();
      ctx.moveTo(a[0], a[1] + off);
      ctx.quadraticCurveTo(c[0], c[1] + off, b[0], b[1] + off);
      ctx.stroke();
    }
  }
  ctx.setLineDash([]);

  // Bulut (çift çizgi), veri ızgarası
  ctx.globalAlpha = 0.35;
  cloud(ctx, 1.06);
  ctx.globalAlpha = 0.9;
  cloud(ctx, 1);
  for (let col = 0; col < 5; col++) {
    for (let row = 0; row < 3; row++) {
      const x = 268 + col * 14;
      const y = 84 + row * 11;
      const on = hash(col * 7 + row * 13 + Math.floor(t * 4)) > 0.62;
      ctx.globalAlpha = on ? 0.95 : 0.3;
      ctx.strokeStyle = on ? accent : line;
      ctx.strokeRect(x, y, 9, 6);
    }
  }
  ctx.strokeStyle = line;

  // Belge yığını (sol) ve süzülen belgeler (alt)
  ctx.globalAlpha = 0.85;
  doc(ctx, 66, 176, 46, 60);
  doc(ctx, 72, 170, 46, 60);
  doc(ctx, 78, 164, 46, 60);
  ctx.globalAlpha = 0.6;
  doc(ctx, 150, 252 + Math.sin(t * 1.4) * 5, 40, 52);
  doc(ctx, 330, 262 + Math.sin(t * 1.2 + 1.5) * 5, 34, 46);

  // Bilgisayar ve ekrandaki belgeler (aktarım ilerledikçe birer birer)
  ctx.globalAlpha = 0.9;
  laptop(ctx);
  const arrived = Math.min(3, Math.floor(Math.max(0, phase - 0.45) / 0.15));
  for (let i = 0; i < 3; i++) {
    ctx.globalAlpha = i < arrived ? 0.95 : 0.18;
    ctx.strokeStyle = i < arrived ? accent : line;
    doc(ctx, 472 + i * 34, 182, 26, 34);
  }
  ctx.strokeStyle = line;
  if (phase > 0.92) {
    ctx.globalAlpha = Math.min(1, (phase - 0.92) / 0.04);
    ctx.strokeStyle = accent;
    ctx.beginPath();
    ctx.arc(578, 166, 8, 0, Math.PI * 2);
    ctx.moveTo(574, 166);
    ctx.lineTo(577, 169);
    ctx.lineTo(582, 162);
    ctx.stroke();
    ctx.strokeStyle = line;
  }

  // Akan kareler: sol şerit (ilk yarı), bulut içi girdap, sağ şerit (ikinci yarı)
  const square = (p: Pt, k: number, a: number) => {
    const s = 3.2;
    ctx.globalAlpha = a;
    if (hash(k) > 0.55) {
      ctx.fillStyle = accent;
      ctx.fillRect(p[0] - s / 2, p[1] - s / 2, s, s);
    } else {
      ctx.strokeStyle = line;
      ctx.strokeRect(p[0] - s / 2, p[1] - s / 2, s, s);
    }
  };
  const N = 26;
  const leftOn = phase < 0.55 ? 1 : Math.max(0, 1 - (phase - 0.55) / 0.1);
  const swirlOn = Math.max(0, Math.min(1, (phase - 0.15) / 0.1)) * Math.max(0, Math.min(1, (0.85 - phase) / 0.1));
  const rightOn = phase > 0.4 ? Math.min(1, (phase - 0.4) / 0.1) : 0;
  for (let i = 0; i < N; i++) {
    for (const lane of [0, 1]) {
      const k = i * 2 + lane;
      const u = (t * 0.32 + i / N + lane * 0.017) % 1;
      if (leftOn > 0) {
        const p = quad(LEFT[0], LEFT[1], LEFT[2], u);
        square([p[0], p[1] + lane * 9], k, leftOn * (0.35 + 0.65 * Math.sin(u * Math.PI)));
      }
      if (swirlOn > 0 && i % 2 === 0) square(SWIRL((u * 1.3) % 1, lane), k + 100, swirlOn * 0.8);
      if (rightOn > 0) {
        const p = quad(RIGHT[0], RIGHT[1], RIGHT[2], u);
        square([p[0], p[1] + lane * 9], k + 200, rightOn * (0.35 + 0.65 * Math.sin(u * Math.PI)));
      }
    }
  }
  // Yığından kopan pikseller (sol yığının sağ kenarında)
  for (let i = 0; i < 8; i++) {
    const u = (t * 0.8 + i / 8) % 1;
    square([124 + u * 10, 172 + hash(i) * 40 - u * 12], i + 300, leftOn * (1 - u));
  }
  ctx.globalAlpha = 1;
}

export type SyncLoaderSize = "screen" | "panel" | "compact";
const SIZE: Record<SyncLoaderSize, number> = { screen: 480, panel: 320, compact: 220 };

/** Yalnız animasyon (yazısız). */
export function SyncAnimation({ size = "panel", className }: { size?: SyncLoaderSize; className?: string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const { reduced } = useMotion();
  const width = SIZE[size];
  const height = Math.round((width * H) / W);

  useEffect(() => {
    const canvas = ref.current;
    if (!canvas || !canvasSupported()) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    ctx.setTransform((width / W) * dpr, 0, 0, (height / H) * dpr, 0, 0);
    const style = getComputedStyle(canvas);
    const line = style.color || "#9fb3c8";
    const accent = style.getPropertyValue("--sync-accent").trim() || style.getPropertyValue("--pcc-accent").trim() || line;
    if (reduced) {
      draw(ctx, CYCLE * 0.7, line, accent);
      return;
    }
    let raf = 0;
    const start = performance.now();
    const loop = (now: number) => {
      draw(ctx, (now - start) / 1000, line, accent);
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, [reduced, width, height]);

  return <canvas ref={ref} aria-hidden className={cn("sync-canvas", className)} style={{ width, height }} />;
}

/** Animasyon + başlık + açıklama (bekleme ekranlarının ortak gövdesi). */
export function SyncLoader({ title, hint, size = "panel", className }: {
  title?: ReactNode;
  hint?: ReactNode;
  size?: SyncLoaderSize;
  className?: string;
}) {
  return (
    <div role="status" aria-live="polite" className={cn("sync-loader", `sync-${size}`, className)}>
      <SyncAnimation size={size} />
      <div className="sync-title">{title ?? tr.common.loading}</div>
      {hint && <div className="sync-hint">{hint}</div>}
    </div>
  );
}

/** Uzun süren işlem (güncelleme kurulumu, paket gönderimi, yedek) boyunca ekranın üstünde bekleme katmanı. */
export function SyncOverlay({ open, title, hint }: { open: boolean; title: ReactNode; hint?: ReactNode }) {
  if (!open) return null;
  return (
    <div className="sync-overlay dark">
      <SyncLoader size="screen" title={title} hint={hint} />
    </div>
  );
}
