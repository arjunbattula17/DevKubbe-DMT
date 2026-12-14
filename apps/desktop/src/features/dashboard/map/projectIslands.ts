// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Proje haritasının saf yerleşimi: her proje, ziyaretçi haritasıyla aynı noktalı ızgarada bir "kara parçası" (ada).
 * Ada alanı (ve nokta sayısı) tıklamayla doğrudan orantılıdır; en küçük ada tek noktadır ki kaybolmasın; adalar
 * ortadaki tek
 * trafik kaynağının çevresine büyükten küçüğe, kaynağa en yakın boş yere dizilir. Kıyı biçimi projenin anahtarından
 * türetilen birkaç sinüsle bozulur (her proje kendi biçimini korur). API'den bağımsız ve deterministiktir. */

export interface IslandInput {
  key: string;
  area: number;
}

export interface Island {
  key: string;
  cx: number;
  cy: number;
  /** Yerleşimde kullanılan daire yarıçapı; kıyı bunun en çok ~%107'sine taşar. */
  r: number;
  phase: readonly [number, number, number];
}

export interface Box {
  w: number;
  h: number;
}

/** Karanın tuvale oranı (kalan deniz ve ışınlar için boşluk). */
const LAND_FRACTION = 0.36;
const GAP = 12;
const MARGIN = 8;
export const HUB_CLEAR = 44;
/** En küçük ada yarıçapı (yerleşim ve etiket için; çizimde tek nokta): 0 tıklamalı/ölçülmeyen proje de haritada
 * bulunur. Büyük tutulursa az tıklamalı projelerin hepsi aynı boyda görünür (kullanıcı geri bildirimi 2026-11-10). */
export const MIN_R = 2.5;

function hash(s: string): number {
  let h = 2166136261;
  for (let i = 0; i < s.length; i += 1) h = Math.imul(h ^ s.charCodeAt(i), 16777619);
  return h >>> 0;
}

/** Kıyı yarıçapı (θ açısında), yerleşim yarıçapına oranla 0,70–1,07 aralığında. */
export function shoreRadius(island: Pick<Island, "r" | "phase">, theta: number): number {
  const [a, b, c] = island.phase;
  return island.r * 0.88 * (1 + 0.11 * Math.sin(3 * theta + a) + 0.07 * Math.sin(5 * theta + b) + 0.04 * Math.sin(9 * theta + c));
}

function tryPlace(items: IslandInput[], radii: number[], box: Box, hub: { x: number; y: number }): Island[] | null {
  const placed: Island[] = [];
  const maxD = Math.hypot(box.w, box.h);
  for (let i = 0; i < items.length; i += 1) {
    const it = items[i]!;
    const r = radii[i]!;
    const hv = hash(it.key);
    const phase = [((hv & 0xff) / 255) * Math.PI * 2, (((hv >> 8) & 0xff) / 255) * Math.PI * 2, (((hv >> 16) & 0xff) / 255) * Math.PI * 2] as const;
    // Altın açıyla kaydırılmış başlangıç: adalar kaynağın çevresine dağılır, hep aynı yöne yığılmaz.
    const start = i * 2.39996;
    let spot: { x: number; y: number } | null = null;
    for (let d = HUB_CLEAR + r; d < maxD && !spot; d += 4) {
      for (let k = 0; k < 72; k += 1) {
        const t = start + (k * Math.PI * 2) / 72;
        const x = hub.x + Math.cos(t) * d;
        const y = hub.y + Math.sin(t) * d;
        if (x - r < MARGIN || x + r > box.w - MARGIN || y - r < MARGIN || y + r > box.h - MARGIN) continue;
        if (Math.hypot(x - hub.x, y - hub.y) < HUB_CLEAR + r) continue;
        if (placed.some((p) => Math.hypot(p.cx - x, p.cy - y) < p.r + r + GAP)) continue;
        spot = { x, y };
        break;
      }
    }
    if (!spot) return null;
    placed.push({ key: it.key, cx: spot.x, cy: spot.y, r, phase });
  }
  return placed;
}

export function layoutIslands(inputs: IslandInput[], box: Box, hub: { x: number; y: number }): Island[] {
  const items = [...inputs].sort((a, b) => b.area - a.area || a.key.localeCompare(b.key));
  if (!items.length) return [];
  const total = items.reduce((a, i) => a + Math.max(0, i.area), 0);
  const base = items.map((i) => (total > 0 && i.area > 0 ? Math.sqrt(((i.area / total) * box.w * box.h * LAND_FRACTION) / Math.PI) : 0));
  // Sığmazsa tüm adalar aynı oranda küçülür (alan oranları korunur); en küçük yarıçap sabit kalır.
  for (let attempt = 0, f = 1; attempt < 25; attempt += 1, f *= 0.92) {
    const out = tryPlace(items, base.map((r) => Math.max(MIN_R, r * f)), box, hub);
    if (out) return out;
  }
  return [];
}

export interface DotGrid {
  step: number;
}

/** Kıyı biçiminin ortalama alanı / yerleşim dairesinin alanı: 0,88² × (1 + (0,11² + 0,07² + 0,04²) / 2). */
const SHORE_AREA = 0.88 ** 2 * (1 + (0.11 ** 2 + 0.07 ** 2 + 0.04 ** 2) / 2);

/** Adanın nokta sayısı: kıyı alanının ızgara hücresine oranı, en az 1 (tıklaması çok az olan proje de bir noktayla
 * görünür). Sayı alandan hesaplanır, ızgaraya düşüşten değil: küçük adalarda ızgara hizası sırayı bozmasın. */
export function dotTarget(r: number, step: number): number {
  return Math.max(1, Math.round((Math.PI * r * r * SHORE_AREA) / (step * step)));
}

/** Izgara noktalarını adalara dağıtır: ada başına tek SVG yolu (sıfır uzunluklu yuvarlak uçlu çizgiler) + nokta sayısı;
 * `sea` hiçbir adaya düşmeyen noktalardır (soluk deniz dokusu). Izgara ziyaretçi haritasıyla aynı: tek satırlar yarım
 * adım kayık. Her ada `dotTarget` kadar noktayı, kıyı biçimine göre merkeze en yakın olanlardan (uzaklık / kıyı
 * yarıçapı) alır: büyük adada biçim korunur, küçükte nokta sayısı tıklamayla orantılı kalır. */
export function islandDots(islands: Island[], box: Box, step: number): { byKey: Map<string, { d: string; count: number }>; sea: string } {
  const rows = Math.floor(box.h / step);
  const cols = Math.floor(box.w / step);
  const at = (r: number, c: number) => ({ x: (c + 0.25) * step + (r % 2 ? step / 2 : 0), y: (r + 0.5) * step });
  const seg = (p: { x: number; y: number }) => `M${p.x.toFixed(1)} ${p.y.toFixed(1)}h0`;
  const owner = new Map<number, string>();
  const byKey = new Map<string, { d: string; count: number }>();
  for (const isl of [...islands].sort((a, b) => b.r - a.r || a.key.localeCompare(b.key))) {
    const reach = isl.r * 1.6 + step;
    const cand: { id: number; q: number; p: { x: number; y: number } }[] = [];
    for (let r = Math.max(0, Math.floor((isl.cy - reach) / step)); r <= Math.min(rows - 1, Math.ceil((isl.cy + reach) / step)); r += 1) {
      for (let c = Math.max(0, Math.floor((isl.cx - reach) / step) - 1); c <= Math.min(cols - 1, Math.ceil((isl.cx + reach) / step)); c += 1) {
        const id = r * cols + c;
        if (owner.has(id)) continue;
        const p = at(r, c);
        const dx = p.x - isl.cx;
        const dy = p.y - isl.cy;
        cand.push({ id, q: Math.hypot(dx, dy) / shoreRadius(isl, Math.atan2(dy, dx)), p });
      }
    }
    cand.sort((a, b) => a.q - b.q || a.id - b.id);
    const take = cand.slice(0, dotTarget(isl.r, step));
    for (const t of take) owner.set(t.id, isl.key);
    byKey.set(isl.key, { d: take.map((t) => seg(t.p)).join(""), count: take.length });
  }
  const sea: string[] = [];
  for (let r = 0; r < rows; r += 1) for (let c = 0; c < cols; c += 1) if (!owner.has(r * cols + c)) sea.push(seg(at(r, c)));
  return { byKey, sea: sea.join("") };
}

export interface LabelBox {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface IslandLabelInput {
  key: string;
  cx: number;
  cy: number;
  r: number;
  /** Ada içine yazılacak ad uzunluğu (karakter) ve yazı boyu; içeriye sığmayan için `outsideText` uzunluğu kullanılır. */
  nameLen: number;
  fs: number;
  outsideLen: number;
}

export type IslandLabel =
  | { key: string; mode: "inside" }
  | { key: string; mode: "outside"; x: number; y: number; anchor: "start" | "middle" | "end" };

const overlaps = (a: LabelBox, b: LabelBox) => a.x < b.x + b.w && a.x + a.w > b.x && a.y < b.y + b.h && a.y + a.h > b.y;

/** Etiket yerleşimi: ad adaya sığıyorsa içine (ad + tıklama), sığmıyorsa adanın üstü/altı/sağı/solundan ilk boş yere;
 * hepsi doluysa üstüne (ad hiç gizlenmez, çakışma en az olsun diye büyükten küçüğe yerleşir). Kutular yaklaşık (tek
 * aralıklı yazı: karakter başına ~0,6 em). */
export function placeIslandLabels(items: IslandLabelInput[], blocked: LabelBox[] = []): Map<string, IslandLabel> {
  const boxes = [...blocked];
  const out = new Map<string, IslandLabel>();
  const sorted = [...items].sort((a, b) => b.r - a.r);
  for (const it of sorted) {
    const nameW = it.nameLen * it.fs * 0.6;
    if (nameW <= it.r * 2.1 && it.r > it.fs * 2.2) {
      boxes.push({ x: it.cx - nameW / 2, y: it.cy - it.fs * 2, w: nameW, h: it.fs * 3.4 });
      out.set(it.key, { key: it.key, mode: "inside" });
    }
  }
  for (const it of sorted) {
    if (out.has(it.key)) continue;
    const w = it.outsideLen * it.fs * 0.6;
    const hgt = it.fs * 1.1;
    const cands: { box: LabelBox; x: number; y: number; anchor: "start" | "middle" | "end" }[] = [
      { box: { x: it.cx - w / 2, y: it.cy - it.r - 3 - hgt, w, h: hgt }, x: it.cx, y: it.cy - it.r - 3 - hgt * 0.25, anchor: "middle" },
      { box: { x: it.cx - w / 2, y: it.cy + it.r + 3, w, h: hgt }, x: it.cx, y: it.cy + it.r + 3 + hgt * 0.75, anchor: "middle" },
      { box: { x: it.cx + it.r + 3, y: it.cy - hgt / 2, w, h: hgt }, x: it.cx + it.r + 3, y: it.cy + hgt * 0.3, anchor: "start" },
      { box: { x: it.cx - it.r - 3 - w, y: it.cy - hgt / 2, w, h: hgt }, x: it.cx - it.r - 3, y: it.cy + hgt * 0.3, anchor: "end" },
    ];
    const free = cands.find((c) => !boxes.some((b) => overlaps(c.box, b))) ?? cands[0]!;
    boxes.push(free.box);
    out.set(it.key, { key: it.key, mode: "outside", x: free.x, y: free.y, anchor: free.anchor });
  }
  return out;
}
