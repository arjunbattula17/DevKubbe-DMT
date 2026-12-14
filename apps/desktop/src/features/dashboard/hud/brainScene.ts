// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Ana sayfa 3B sahnesi (Faz 66): "ana çekirdek" — küre içinde noktalar ve aralarındaki bağlantılardan oluşan ağ,
 * yörüngedeki projelerden çekirdeğe akan veri hatları, radar platformu. (İlk sürümdeki beyin biçimi kullanıcı
 * isteğiyle kaldırıldı; dosya ve bazı değişken adları "brain" olarak kaldı.)
 *
 * Görsel dil ve bazı gölgelendirici teknikleri (radar taraması, ışık konisi, zemin ızgarası, parçacıklar, son işlem,
 * kare hızından bağımsız yaylar) HX-7 Tactical HUD'dan uyarlanmıştır: github.com/HOFFMAN-ALTERNATIVE/webgpu-hud,
 * MIT lisansı, (c) 2026 Herman Hoffman. Orijinali TSL/WebGPU; burada WebGL (GLSL) karşılıkları yazıldı.
 * Ayrıntılı analiz: docs/tasarim/hud-referans-analizi.md.
 *
 * Bu modül React bilmez; BrainView.tsx tembel yükler (three.js ayrı parçada kalır). Sahnedeki her şey tohumlu
 * rastgelelikle üretilir: beyin her açılışta aynı görünür.
 */
import * as THREE from "three";
import { EffectComposer } from "three/addons/postprocessing/EffectComposer.js";
import { OutputPass } from "three/addons/postprocessing/OutputPass.js";
import { RenderPass } from "three/addons/postprocessing/RenderPass.js";
import { ShaderPass } from "three/addons/postprocessing/ShaderPass.js";
import { UnrealBloomPass } from "three/addons/postprocessing/UnrealBloomPass.js";
import { maskFromSrc } from "./logoMask";
import { createSculpture, type LogoMask } from "./particleSculpture";

export type NodeTone = "ok" | "warn" | "bad" | "idle";

/**
 * Yörüngedeki düğüm. Dış halka: projeler (veri kaynakları). İç halka: çekirdeğin tuttuğu veri türleri (sayfa,
 * bulgu, görev…). Her düğümden beyne veri hatları gider; darbeler düğümden beyne akar.
 */
export interface SceneNode {
  key: string;
  ring: "outer" | "inner";
  tone: NodeTone;
  /** 0..1: düğüm boyutu (ör. sayfa sayısının en büyüğe oranı); ölçülmediyse 0. */
  weight: number;
}

/** Ekrandaki etiket konumu (CSS pikseli). `key`: "core", "ring" ya da düğüm anahtarı. */
export interface ScreenAnchor {
  key: string;
  x: number;
  y: number;
  /** Beynin arkasında kalıyor (etiket soluklaşır). */
  behind: boolean;
  /** "ring": beynin ekrandaki yarıçapı (piksel); nişangâh halkası buna göre büyür. */
  r?: number;
}

export type Tier = "low" | "medium" | "high";

export interface BrainScene {
  readonly tier: Tier;
  setNodes(list: readonly SceneNode[]): void;
  setMotion(reduced: boolean): void;
  setPaused(paused: boolean): void;
  setHighlight(key: string | null): void;
  /** Kullanıcı sürüklemesi: küreyi döndürür (radyan; ataletle söner). */
  nudgeYaw(delta: number): void;
  /** Proje logoları (görsel veri adresleri, sırasıyla): çekirdek küre ve kubbeden sonra bunları çizer. */
  setLogos(srcs: readonly string[]): void;
  /** Sağ tuşla sürükleme: kamera çekirdeğin çevresinde döner (yatay/dikey, radyan). */
  orbitBy(dYaw: number, dPitch: number): void;
  /** Tıklama: imleç çekirdekteyse sıradaki biçime geçer (yedek kürede yüzeyde dalga yayar). */
  tap(): void;
  /** Basılı tutma (sürüklemeden): parçacıklar imlece çekilir. */
  setPress(down: boolean): void;
  /** Yakınlaştırma çarpanı (0.7..1.7); 1 = varsayılan. */
  zoomBy(factor: number): void;
  resetView(): void;
  /** Çekirdeğin ortalanacağı alan (kanvas içinde, CSS pikseli); yoksa kanvasın tamamı. */
  setFocus(rect: { x: number; y: number; w: number; h: number } | null): void;
  /** 0..1: açık kritik sorun yükü (renk sapması ve kırmızı ton hafifçe artar). */
  setAlert(level: number): void;
  /** İmlecin kanvas içindeki yeri, -1..1 (dışındaysa daha büyük; itme kapanır). */
  setPointer(x: number, y: number): void;
  resize(width: number, height: number): void;
  onFrame(cb: ((anchors: readonly ScreenAnchor[]) => void) | null): void;
  dispose(): void;
}

// ---- yardımcılar -------------------------------------------------------------------------------------------------

/** mulberry32: küçük, hızlı, tohumlu PRNG. */
function prng(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Kare hızından bağımsız üstel yumuşatma (aynı yarı ömür 30/60/144 fps'de aynı görünür). */
export function damp(current: number, target: number, halfLife: number, dt: number): number {
  if (halfLife <= 0) return target;
  return target + (current - target) * 2 ** (-dt / halfLife);
}

interface Spring {
  value: number;
  velocity: number;
}

/** Kritik sönümlü yay, kapalı biçimde (aşma yok, her dt'de kararlı). */
export function stepSpring(s: Spring, target: number, omega: number, dt: number): Spring {
  const x = s.value - target;
  const e = Math.exp(-omega * dt);
  const tmp = (s.velocity + omega * x) * dt;
  return { value: target + (x + tmp) * e, velocity: (s.velocity - omega * tmp) * e };
}

export function pickTier(cores: number, width: number, height: number, dpr: number): Tier {
  const pixels = width * height * dpr * dpr;
  if (cores <= 2) return "low";
  if (cores < 6 || pixels > 6_000_000) return "medium";
  return "high";
}

/** `sim`: GPU parçacık heykelinin doku kenarı (parçacık sayısı = sim²; low 16K, medium 37K, high 65K). */
const TIERS: Record<Tier, { neurons: number; sim: number; maxDpr: number; bloom: number }> = {
  low: { neurons: 1800, sim: 128, maxDpr: 1, bloom: 0.5 },
  medium: { neurons: 2600, sim: 192, maxDpr: 1.5, bloom: 0.58 },
  high: { neurons: 3200, sim: 256, maxDpr: 2, bloom: 0.65 },
};

// Renkler (sRGB onaltılı; THREE.Color doğrusal alana çevirir, OutputPass ekrana geri çevirir).
const HEX = { cyan: 0x19f0ff, teal: 0x3dffc5, magenta: 0xff2bd6, amber: 0xffc23d, red: 0xff2b55, deep: 0x1450ff, dim: 0x6f8fa8 };
const col = (hex: number) => new THREE.Color(hex);
const TONE_COLOR: Record<NodeTone, number> = { ok: HEX.cyan, warn: HEX.amber, bad: HEX.red, idle: HEX.dim };

/** Parçacık küresinin yarıçapı (yerel birim). */
const SPHERE_R = 1.0;

// ---- çizgi (bağlantı) geometrisi ------------------------------------------------------------------------------------

/** Tüm bağlantılar tek biçimde çizilir: her köşede eğri boyunca konum (aT), darbe tohumu, renk, taban parlaklık. */
class LineBuilder {
  pos: number[] = [];
  t: number[] = [];
  seed: number[] = [];
  color: number[] = [];
  base: number[] = [];
  sharp: number[] = [];
  proj: number[] = [];

  /** Noktalar dizisini (eğri) parçalara böler; t 0 → 1 kaynaktan hedefe. */
  add(points: readonly THREE.Vector3[], seed: readonly [number, number, number], c: THREE.Color, base: number, sharp: number, proj = -1) {
    const n = points.length - 1;
    for (let i = 0; i < n; i++) {
      for (const k of [i, i + 1]) {
        const p = points[k]!;
        this.pos.push(p.x, p.y, p.z);
        this.t.push(k / n);
        this.seed.push(seed[0], seed[1], seed[2]);
        this.color.push(c.r, c.g, c.b);
        this.base.push(base);
        this.sharp.push(sharp);
        this.proj.push(proj);
      }
    }
  }

  geometry(): THREE.BufferGeometry {
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(this.pos, 3));
    g.setAttribute("aT", new THREE.Float32BufferAttribute(this.t, 1));
    g.setAttribute("aSeed", new THREE.Float32BufferAttribute(this.seed, 3));
    g.setAttribute("aColor", new THREE.Float32BufferAttribute(this.color, 3));
    g.setAttribute("aBase", new THREE.Float32BufferAttribute(this.base, 1));
    g.setAttribute("aSharp", new THREE.Float32BufferAttribute(this.sharp, 1));
    g.setAttribute("aProj", new THREE.Float32BufferAttribute(this.proj, 1));
    return g;
  }
}

function bezier(a: THREE.Vector3, ctrl: THREE.Vector3, b: THREE.Vector3, segments: number): THREE.Vector3[] {
  const curve = new THREE.QuadraticBezierCurve3(a, ctrl, b);
  return curve.getPoints(segments);
}

const LINE_VERT = /* glsl */ `
attribute float aT; attribute vec3 aSeed; attribute vec3 aColor; attribute float aBase; attribute float aSharp; attribute float aProj;
uniform float uHighlight;
varying float vT; varying vec3 vSeed; varying vec3 vColor; varying float vBase; varying float vSharp; varying float vHi; varying float vFog;
void main() {
  vT = aT; vSeed = aSeed; vColor = aColor; vBase = aBase; vSharp = aSharp;
  vHi = (aProj >= 0.0 && abs(aProj - uHighlight) < 0.5) ? 1.0 : 0.0;
  vec4 mv = modelViewMatrix * vec4(position, 1.0);
  vFog = smoothstep(15.0, 6.5, -mv.z);
  gl_Position = projectionMatrix * mv;
}`;

// Darbe: eğri boyunca ilerleyen parlak baş + arkasında sönen iz. Her turda tohuma göre ateşler ya da susar.
const LINE_FRAG = /* glsl */ `
uniform float uTime; uniform float uPulse;
varying float vT; varying vec3 vSeed; varying vec3 vColor; varying float vBase; varying float vSharp; varying float vHi; varying float vFog;
void main() {
  float cyc = uTime * vSeed.y * (1.0 + vHi * 0.8) + vSeed.x;
  float head = fract(cyc);
  float k = floor(cyc);
  float fire = step(vSeed.z, fract(sin(k * 12.9898 + vSeed.x * 78.233) * 43758.5453));
  fire = max(fire, vHi);
  float d = vT - head;
  float pulse = exp(-d * d * vSharp) * fire;
  float trail = (d < 0.0 ? exp(d * 9.0) : 0.0) * fire * 0.3;
  float a = vBase * (1.0 + vHi * 1.6) + (pulse * 1.1 + trail) * uPulse;
  vec3 c = mix(vColor, vec3(1.0), pulse * 0.55);
  gl_FragColor = vec4(c * a * vFog, 1.0);
}`;

// ---- sahne -------------------------------------------------------------------------------------------------------

const BRAIN_Y = 2.0;
/** Çekirdek grubunun ölçeği (küre yerel SPHERE_R yarıçaplı). Küçük ve derli toplu tutulur. */
const BRAIN_SCALE = 1.0;
const ORBIT_R = 1.95;
const ORBIT_TILT = 0.22;
/** Kamera yükseklik açısı sınırı (radyan): biraz alttan bakıştan neredeyse tepeden bakışa. */
const PITCH_MIN = -0.15;
const PITCH_MAX = 1.35;
const INNER_R = 1.55;
const INNER_TILT = -0.32;

const TIER_ORDER: readonly Tier[] = ["low", "medium", "high"];

/** Donanımın seçtiği kademe, animasyon kalitesinin üst sınırını aşamaz (Faz 85: Performans → low, Dengeli → medium). */
export function capTier(tier: Tier, max?: Tier): Tier {
  if (!max) return tier;
  return TIER_ORDER.indexOf(tier) > TIER_ORDER.indexOf(max) ? max : tier;
}

export function createBrainScene(canvas: HTMLCanvasElement, opts: { onLost?: () => void; maxTier?: Tier } = {}): BrainScene {
  const width0 = Math.max(1, canvas.clientWidth);
  const height0 = Math.max(1, canvas.clientHeight);
  const tier = capTier(pickTier(navigator.hardwareConcurrency || 4, width0, height0, window.devicePixelRatio || 1), opts.maxTier);
  const q = TIERS[tier];

  const renderer = new THREE.WebGLRenderer({ canvas, antialias: tier !== "low", alpha: false, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, q.maxDpr));
  renderer.setSize(width0, height0, false);
  renderer.setClearColor(0x02040a, 1);

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(42, width0 / height0, 0.05, 250);
  const target = new THREE.Vector3(0, 1.6, 0);

  const disposables: { dispose(): void }[] = [];
  const keep = <T extends { dispose(): void }>(x: T): T => {
    disposables.push(x);
    return x;
  };

  const U = {
    uTime: { value: 0 },
    uFlicker: { value: 1 },
    uPulse: { value: 1 },
    uHighlight: { value: -1 },
    uScale: { value: 1 },
    uSweep: { value: 0 },
    uAlert: { value: 0 },
  };
  const C = {
    cyan: col(HEX.cyan),
    teal: col(HEX.teal),
    magenta: col(HEX.magenta),
    deep: col(HEX.deep),
    white: new THREE.Color(1, 1, 1),
  };
  const additive = (vertexShader: string, fragmentShader: string, uniforms: Record<string, THREE.IUniform>, side: THREE.Side = THREE.FrontSide) =>
    keep(
      new THREE.ShaderMaterial({
        vertexShader,
        fragmentShader,
        uniforms,
        transparent: true,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
        side,
      }),
    );

  // -- gökyüzü: derin uzay gradyanı + ufukta mavi ışıma (sahne arka planı) --
  {
    const mat = keep(
      new THREE.ShaderMaterial({
        side: THREE.BackSide,
        depthWrite: false,
        uniforms: { uTop: { value: col(0x010208) }, uBottom: { value: col(0x071229) }, uGlow: { value: col(0x0b2a52) } },
        vertexShader: /* glsl */ `varying vec3 vDir; void main(){ vDir = normalize(position); gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }`,
        fragmentShader: /* glsl */ `
          uniform vec3 uTop; uniform vec3 uBottom; uniform vec3 uGlow; varying vec3 vDir;
          void main(){ float y = vDir.y; vec3 c = mix(uBottom, uTop, smoothstep(-0.2, 0.6, y));
            c += uGlow * exp(-abs(y - 0.02) * 9.0) * 0.6; gl_FragColor = vec4(c, 1.0); }`,
      }),
    );
    scene.add(new THREE.Mesh(keep(new THREE.SphereGeometry(120, 32, 16)), mat));
  }

  // -- zemin ızgarası: uzaklıkla sönen çizgiler, merkezden dışa yayılan nabız --
  {
    const mat = additive(
      /* glsl */ `varying vec3 vW; void main(){ vec4 w = modelMatrix * vec4(position,1.0); vW = w.xyz; gl_Position = projectionMatrix * viewMatrix * w; }`,
      /* glsl */ `
        uniform float uTime; uniform vec3 uDeep; uniform vec3 uCyan; varying vec3 vW;
        void main(){
          vec2 p = vW.xz; vec2 g = abs(fract(p * 1.25) - 0.5);
          float lines = min(smoothstep(0.47, 0.5, g.x) + smoothstep(0.47, 0.5, g.y), 1.0);
          vec2 big = abs(fract(p * 0.25) - 0.5);
          float major = min(smoothstep(0.485, 0.5, big.x) + smoothstep(0.485, 0.5, big.y), 1.0);
          float dist = length(p);
          float fade = exp(-dist * 0.16) * (smoothstep(2.9, 3.4, dist) * 0.8 + 0.2);
          float pulse = exp(-abs(fract(dist * 0.08 - uTime * 0.12) - 0.5) * 30.0) * 0.6;
          gl_FragColor = vec4((uDeep * (lines * 0.35 + major * 0.7) + uCyan * major * pulse) * fade, 1.0);
        }`,
      { uTime: U.uTime, uDeep: { value: C.deep }, uCyan: { value: C.cyan } },
      THREE.DoubleSide,
    );
    const grid = new THREE.Mesh(keep(new THREE.PlaneGeometry(80, 80)), mat);
    grid.rotation.x = -Math.PI / 2;
    grid.position.y = -0.02;
    scene.add(grid);
  }

  // -- radar platformu: halkalar, kerteler, fosfor izli tarama ışını (tek fragment) --
  {
    const mat = additive(
      /* glsl */ `varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }`,
      /* glsl */ `
        uniform float uSweep; uniform float uTime; uniform float uFlicker; uniform vec3 uCyan; uniform vec3 uTeal; varying vec2 vUv;
        float line(float d, float w){ return 1.0 - smoothstep(w * 0.5, w, d); }
        void main(){
          vec2 p = (vUv - 0.5) * 2.0; float r = length(p);
          float bearing = fract(atan(p.x, p.y) / 6.2831853 + 1.0);
          float behind = fract(uSweep - bearing);
          float trail = exp(-behind * 9.0) * 0.9 + exp(-behind * 60.0) * 1.6;
          float rings = line(abs(fract(r * 4.0 + 0.5) - 0.5), 0.03) * 0.32;
          float fine = line(abs(fract(r * 16.0 + 0.5) - 0.5), 0.05) * 0.05;
          float tickMask = smoothstep(0.9, 0.93, r) * (1.0 - smoothstep(0.985, 1.0, r));
          float ticks = line(abs(fract(bearing * 72.0) - 0.5), 0.06) * tickMask * 0.5;
          float major = line(abs(fract(bearing * 8.0) - 0.5), 0.01) * smoothstep(0.82, 0.86, r) * 0.9;
          float axes = max(line(abs(p.x), 0.004), line(abs(p.y), 0.004)) * 0.22;
          float rim = line(abs(r - 1.0), 0.012) * 0.9;
          float inside = 1.0 - step(1.0, r);
          float glow = exp(-r * 2.5) * 0.035;
          float lines = rings + fine + ticks + major + axes;
          float sweepGlow = trail * inside * smoothstep(0.0, 0.08, r);
          vec3 rgb = uCyan * (lines + rim + glow) * max(inside, rim) + uTeal * sweepGlow * 0.28 + uTeal * lines * sweepGlow * 1.2;
          float alpha = min(inside * 0.92 + rim, 1.0);
          gl_FragColor = vec4(rgb * alpha, 1.0);
        }`,
      { uSweep: U.uSweep, uTime: U.uTime, uFlicker: U.uFlicker, uCyan: { value: C.cyan }, uTeal: { value: C.teal } },
      THREE.DoubleSide,
    );
    const disc = new THREE.Mesh(keep(new THREE.PlaneGeometry(6, 6)), mat);
    disc.rotation.x = -Math.PI / 2;
    disc.position.y = 0.01;
    scene.add(disc);
  }

  // -- ışık konisi: platformdan beyne yükselen katmanlı akış (gerçek hacim değil, ucuz katmanlar) --
  for (let layer = 0; layer < 3; layer++) {
    const mat = additive(
      /* glsl */ `varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }`,
      /* glsl */ `
        uniform float uTime; uniform float uLayer; uniform vec3 uColor; varying vec2 vUv;
        void main(){
          float streaks = sin(vUv.x * 6.2831853 * (18.0 + uLayer * 7.0) + uTime * (1.5 + uLayer)) * 0.5 + 0.5;
          float rise = fract(vUv.y * 3.0 - uTime * (0.6 + uLayer * 0.2));
          float fade = pow(vUv.y, 1.6) * (1.0 - smoothstep(0.88, 1.0, vUv.y));
          float a = fade * (streaks * 0.5 + 0.5) * (rise * 0.4 + 0.6) * (0.1 - uLayer * 0.022);
          gl_FragColor = vec4(uColor * a, 1.0);
        }`,
      { uTime: U.uTime, uLayer: { value: layer }, uColor: { value: C.cyan.clone().lerp(C.deep, layer / 3) } },
      THREE.DoubleSide,
    );
    const r = 1 - layer * 0.18;
    const h = BRAIN_Y - 0.8;
    const cone = new THREE.Mesh(keep(new THREE.CylinderGeometry(0.85 * r, 0.12, h, 96, 1, true)), mat);
    cone.position.y = h / 2;
    scene.add(cone);
  }

  // -- çekirdek grubu: parçacık küresi (imleçten kaçar), proje yörüngesi ve düğümleri --
  // Görsel referans: animorio.com "The particle sphere that repels from the pointer" (davranış yeniden yazıldı):
  // Fibonacci düzeninde mor ışık noktaları; imleç geçince noktalar yaylanarak kenara kaçar ve hafifçe sekerek döner;
  // tıklama yüzeyde dalga yayar; sürükleme küreyi ataletle döndürür.
  const brain = new THREE.Group();
  brain.position.y = BRAIN_Y;
  brain.scale.setScalar(BRAIN_SCALE);
  scene.add(brain);
  const sphereGroup = new THREE.Group();
  brain.add(sphereGroup);

  const rnd = prng(0xb7a1);
  /** Proje hatlarının bağlandığı yüzey noktaları (yörünge grubunun yerel koordinatında, dönmez). */
  const cortex: { p: THREE.Vector3 }[] = [];
  const sphereU = {
    uR: { value: SPHERE_R },
    uPtr: { value: new THREE.Vector3(0, 0, 10) },
    uPush: { value: 0 },
    uWave: { value: new THREE.Vector3(0, 1, 0) },
    uWaveT: { value: -1 },
  };
  // Parçacık heykeli (GPU benzetimi). Kayan noktalı dokuya çizilemiyorsa eski nokta küresi çizilir.
  const sculpture = createSculpture(renderer, { size: q.sim, scale: U.uScale, alert: U.uAlert, seed: prng(0x5c17) });
  if (sculpture) {
    keep(sculpture);
    sphereGroup.add(sculpture.points);
  }
  {
    const n = q.neurons;
    const dirs = new Float32Array(n * 3);
    const seeds = new Float32Array(n);
    const golden = Math.PI * (3 - Math.sqrt(5));
    for (let i = 0; i < n; i++) {
      const y = 1 - (i / (n - 1)) * 2;
      const r = Math.sqrt(Math.max(0, 1 - y * y));
      const th = golden * i;
      dirs.set([Math.cos(th) * r, y, Math.sin(th) * r], i * 3);
      seeds[i] = rnd();
      if (i % 9 === 0) cortex.push({ p: new THREE.Vector3(Math.cos(th) * r, y, Math.sin(th) * r).multiplyScalar(SPHERE_R) });
    }
    const g = keep(new THREE.BufferGeometry());
    g.setAttribute("position", new THREE.Float32BufferAttribute(dirs, 3));
    g.setAttribute("aSeed", new THREE.Float32BufferAttribute(seeds, 1));
    const mat = additive(
      /* glsl */ `
        attribute float aSeed;
        uniform float uTime; uniform float uScale; uniform float uR;
        uniform vec3 uPtr; uniform float uPush; uniform vec3 uWave; uniform float uWaveT;
        varying float vLight; varying float vFog; varying float vPushed;
        void main(){
          vec3 dir = normalize(position);
          vec3 p = dir * uR;
          // Dalga: tıklanan noktadan yüzey boyunca yayılır ve söner.
          float ang = acos(clamp(dot(dir, normalize(uWave)), -1.0, 1.0));
          float front = ang * uR - uWaveT * 1.7;
          float wave = sin(front * 16.0) * exp(-front * front * 5.0) * exp(-uWaveT * 1.3) * step(0.0, uWaveT);
          p += dir * wave * 0.07;
          // İtme: imlecin yüzeydeki noktasından yana ve dışa kaçar (güç yaylı, bırakınca sekerek döner).
          vec3 away = p - uPtr;
          float d = length(away);
          float f = exp(-d * d / 0.085) * uPush;
          vec3 side = away - dir * dot(away, dir);
          float sl = length(side);
          vec3 tangent = sl > 1e-4 ? side / sl : vec3(0.0);
          p += (tangent * 0.26 + dir * 0.1) * f;
          vPushed = clamp(abs(f), 0.0, 1.0);
          // Her noktada çok hafif nefes.
          p += dir * sin(uTime * 1.2 + aSeed * 40.0) * 0.005;
          vec4 mv = modelViewMatrix * vec4(p, 1.0);
          vec3 nView = normalize(normalMatrix * dir);
          vLight = 0.32 + 0.68 * max(nView.z, 0.0); // kameraya bakan yüz parlak, arka yüz soluk
          vFog = smoothstep(14.0, 6.0, -mv.z);
          gl_PointSize = (0.024 + vPushed * 0.014) * uScale / -mv.z;
          gl_Position = projectionMatrix * mv;
        }`,
      /* glsl */ `
        uniform vec3 uDeep; uniform vec3 uLight;
        varying float vLight; varying float vFog; varying float vPushed;
        void main(){
          float r = length(gl_PointCoord - 0.5) * 2.0; if (r > 1.0) discard;
          float dotv = smoothstep(1.0, 0.2, r);
          vec3 c = mix(uDeep, uLight, vLight) + vec3(0.35) * vPushed;
          gl_FragColor = vec4(c * dotv * vLight * vFog, 1.0);
        }`,
      { uTime: U.uTime, uScale: U.uScale, uDeep: { value: col(0x4a3cff) }, uLight: { value: col(0xc4b5ff) }, ...sphereU },
    );
    const pts = new THREE.Points(g, mat);
    pts.frustumCulled = false;
    if (!sculpture) sphereGroup.add(pts);
  }

  // Kürenin arkasında hafif mor hale.
  {
    const g = keep(new THREE.BufferGeometry());
    g.setAttribute("position", new THREE.Float32BufferAttribute([0, 0, 0], 3));
    const mat = additive(
      /* glsl */ `uniform float uScale; uniform float uR;
        void main(){ vec4 mv = modelViewMatrix * vec4(position,1.0); gl_PointSize = uR * 5.2 * uScale / -mv.z; gl_Position = projectionMatrix * mv; }`,
      /* glsl */ `uniform vec3 uColor;
        void main(){ float r = length(gl_PointCoord - 0.5) * 2.0; float a = exp(-r * r * 4.0) * 0.07;
          gl_FragColor = vec4(uColor * a, 1.0); }`,
      { uScale: U.uScale, uR: sphereU.uR, uColor: { value: col(0x6a4cff) } },
    );
    const halo = new THREE.Points(g, mat);
    halo.frustumCulled = false;
    halo.renderOrder = -1;
    brain.add(halo);
  }

  const lineMat = () =>
    additive(LINE_VERT, LINE_FRAG, { uTime: U.uTime, uPulse: U.uPulse, uHighlight: U.uHighlight });

  // Proje yörüngesi (kesikli halka).
  {
    const mat = additive(
      /* glsl */ `varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }`,
      /* glsl */ `uniform vec3 uColor; uniform float uAlpha; uniform float uDash; varying vec2 vUv;
        void main(){ float f = fract(vUv.x * uDash);
          float dashes = smoothstep(0.35, 0.45, f) * (1.0 - smoothstep(0.85, 0.95, f));
          gl_FragColor = vec4(uColor * (dashes * 0.9 + 0.12) * uAlpha, 1.0); }`,
      { uColor: { value: C.cyan }, uAlpha: { value: 0.3 }, uDash: { value: 120 } },
    );
    const ring = new THREE.Mesh(keep(new THREE.TorusGeometry(ORBIT_R, 0.006, 6, 320)), mat);
    ring.rotation.set(Math.PI / 2 + ORBIT_TILT, 0, 0);
    brain.add(ring);
  }

  // -- yörünge düğümleri ve veri hatları (setNodes ile yeniden kurulur) --
  // Proje: halka + nokta + yayılan dalga. Veri türü: elmas çerçeve + nokta (iki tür ilk bakışta ayrılır).
  const nodeGroup = new THREE.Group();
  brain.add(nodeGroup);
  let nodeKeys: string[] = [];
  let nodeLocal: THREE.Vector3[] = [];
  const nodeMat = additive(
    /* glsl */ `
      attribute vec3 aColor; attribute float aSize; attribute float aIndex; attribute float aKind;
      uniform float uScale; uniform float uTime; uniform float uHighlight;
      varying vec3 vColor; varying float vHi; varying float vPing; varying float vKind;
      void main(){
        vColor = aColor; vKind = aKind; vHi = abs(aIndex - uHighlight) < 0.5 ? 1.0 : 0.0;
        vPing = fract(uTime * 0.45 + aIndex * 0.137);
        vec4 mv = modelViewMatrix * vec4(position, 1.0);
        gl_PointSize = aSize * (1.0 + vHi * 0.6) * uScale / -mv.z;
        gl_Position = projectionMatrix * mv;
      }`,
    /* glsl */ `
      varying vec3 vColor; varying float vHi; varying float vPing; varying float vKind;
      float line(float d, float w){ return 1.0 - smoothstep(w * 0.5, w, d); }
      void main(){
        vec2 q = (gl_PointCoord - 0.5) * 2.0;
        float r = length(q); if (r > 1.0) discard;
        float center = exp(-r * r * 22.0) * 2.2;
        float shape = vKind > 0.5
          ? line(abs(abs(q.x) + abs(q.y) - 0.62), 0.1) * 1.1
          : line(abs(r - 0.55), 0.09) * 0.9;
        float ping = line(abs(r - vPing), 0.08) * (1.0 - vPing) * 0.8 * (1.0 - vKind);
        gl_FragColor = vec4(vColor * (center + shape + ping) * (0.85 + vHi * 0.8), 1.0);
      }`,
    { uScale: U.uScale, uTime: U.uTime, uHighlight: U.uHighlight },
  );

  const linkMat = lineMat();

  /** Düğüm ve hatların geometrisi atılır; malzemeler paylaşılır (sahneyle birlikte atılır). */
  function clearNodes() {
    for (const child of [...nodeGroup.children]) {
      nodeGroup.remove(child);
      (child as THREE.Points | THREE.LineSegments).geometry.dispose();
    }
  }

  function setNodes(list: readonly SceneNode[]) {
    clearNodes();
    nodeKeys = list.map((n) => n.key);
    nodeLocal = [];
    if (!list.length) return;
    const pos: number[] = [];
    const colors: number[] = [];
    const sizes: number[] = [];
    const index: number[] = [];
    const kinds: number[] = [];
    const lb = new LineBuilder();
    const r2 = prng(0x0b17 + list.length);
    const counts = { outer: list.filter((n) => n.ring === "outer").length, inner: list.filter((n) => n.ring === "inner").length };
    const seen = { outer: 0, inner: 0 };
    const tilt = { outer: new THREE.Matrix4().makeRotationX(ORBIT_TILT), inner: new THREE.Matrix4().makeRotationX(INNER_TILT) };
    list.forEach((n, i) => {
      const inner = n.ring === "inner";
      const k = seen[n.ring]++;
      const radius = inner ? INNER_R : ORBIT_R;
      const ang = (k / Math.max(1, counts[n.ring])) * Math.PI * 2 + (inner ? 1.1 : 0.4);
      const local = new THREE.Vector3(Math.cos(ang) * radius, 0, Math.sin(ang) * radius).applyMatrix4(tilt[n.ring]);
      nodeLocal.push(local);
      const c = col(TONE_COLOR[n.tone]);
      pos.push(local.x, local.y, local.z);
      colors.push(c.r, c.g, c.b);
      sizes.push((inner ? 0.15 : 0.16) + Math.min(1, Math.max(0, n.weight)) * 0.14);
      index.push(i);
      kinds.push(inner ? 1 : 0);
      // Hedef: düğüme bakan korteks nöronları; veri düğümden beyne akar (t: 0 → 1).
      const dir = local.clone().normalize();
      const facing = cortex
        .map((nn) => ({ nn, s: nn.p.clone().normalize().dot(dir) }))
        .sort((a, b) => b.s - a.s)
        .slice(0, 24);
      const lines = inner ? 2 : 3;
      for (let m = 0; m < lines; m++) {
        const t = facing[Math.floor(r2() * facing.length)]?.nn.p;
        if (!t) continue;
        const lift = inner ? 0.12 + m * 0.06 : 0.25 + m * 0.1;
        const ctrl = local.clone().add(t).multiplyScalar(0.5).addScaledVector(dir, inner ? 0.18 : 0.35).add(new THREE.Vector3(0, lift, 0));
        const base = n.tone === "idle" ? 0.05 : 0.1;
        const activity = n.tone === "idle" ? 0.85 : 0.25;
        lb.add(bezier(local, ctrl, t, inner ? 16 : 22), [r2(), 0.35 + r2() * 0.25, activity], c, base, 200, i);
      }
    });
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
    g.setAttribute("aColor", new THREE.Float32BufferAttribute(colors, 3));
    g.setAttribute("aSize", new THREE.Float32BufferAttribute(sizes, 1));
    g.setAttribute("aIndex", new THREE.Float32BufferAttribute(index, 1));
    g.setAttribute("aKind", new THREE.Float32BufferAttribute(kinds, 1));
    const nodes = new THREE.Points(g, nodeMat);
    nodes.frustumCulled = false;
    const links = new THREE.LineSegments(lb.geometry(), linkMat);
    links.frustumCulled = false;
    nodeGroup.add(links, nodes);
  }

  // -- son işlem: ışıma (bloom) → renk sapması, vinyet (gren ve tarama çizgisi yok: ekran parazitsiz) --
  const composer = new EffectComposer(renderer);
  composer.addPass(new RenderPass(scene, camera));
  const bloom = new UnrealBloomPass(new THREE.Vector2(width0, height0), q.bloom, 0.4, 0.4);
  composer.addPass(bloom);
  // Malzeme olarak verilir: düz nesne verilirse ShaderPass uniform'ları kopyalar ve ortak zaman (uTime) kopar.
  const finalMat = keep(new THREE.ShaderMaterial({
    uniforms: { tDiffuse: { value: null }, uTime: U.uTime, uFlicker: U.uFlicker, uPointer: { value: 0 }, uAlert: U.uAlert },
    vertexShader: /* glsl */ `varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }`,
    fragmentShader: /* glsl */ `
      uniform sampler2D tDiffuse; uniform float uTime; uniform float uFlicker; uniform float uPointer; uniform float uAlert; varying vec2 vUv;
      void main(){
        vec2 dir = vUv - 0.5; float dist = length(dir);
        float ca = (0.0018 + uAlert * 0.0025) * dist * 1.4 + uPointer * 0.0006 * uFlicker;
        vec2 sh = dir * ca;
        vec3 c = vec3(texture2D(tDiffuse, vUv + sh).r, texture2D(tDiffuse, vUv).g, texture2D(tDiffuse, vUv - sh).b);
        float vig = 1.0 - smoothstep(0.35, 0.95, dist * 1.15);
        vec3 tint = mix(vec3(1.0), vec3(1.15, 0.85, 0.9), uAlert * 0.35);
        c = c * (vig * 0.8 + 0.2) * tint;
        gl_FragColor = vec4(c, 1.0);
      }`,
  }));
  const finalPass = new ShaderPass(finalMat);
  composer.addPass(finalPass);
  composer.addPass(new OutputPass());

  // -- boyut, kamera kadrajı --
  let cssW = width0;
  let cssH = height0;
  let started = false;
  function resize(w: number, h: number) {
    const nw = Math.max(1, w);
    const nh = Math.max(1, h);
    // Tuvalin boyutunu atamak (aynı değer olsa bile) çizim alanını siler: boyut değişmediyse dokunulmaz, yoksa o karede
    // ekrana boş (siyah) tuval çıkar — kapsayıcı yeniden ölçüldükçe ana sayfada "fotoğraf çekiliyor" gibi kararma olurdu.
    if (started && nw === cssW && nh === cssH) return;
    cssW = nw;
    cssH = nh;
    renderer.setSize(cssW, cssH, false);
    composer.setSize(cssW, cssH);
    const dbh = renderer.getDrawingBufferSize(new THREE.Vector2()).y;
    U.uScale.value = dbh / (2 * Math.tan(THREE.MathUtils.degToRad(camera.fov) / 2));
    dirty = true;
    if (started) {
      // Silinen tuval bir sonraki kareyi beklemeden yeniden çizilir (boyut gerçekten değiştiğinde de boş kare yok).
      frame(yawS.value, pitchS.value, zoomShown);
      composer.render(0);
    }
  }

  let focus: { x: number; y: number; w: number; h: number } | null = null;

  function frame(yaw: number, pitch: number, zoom: number) {
    const fw = focus?.w ?? cssW;
    const fh = focus?.h ?? cssH;
    const a = Math.max(0.3, fw / fh);
    const k = a >= 1.2 ? 0 : Math.min(1, (1.2 - a) / 0.9); // 0 yatay, 1 dar/dikey
    camera.fov = 42 + 14 * k;
    camera.aspect = cssW / cssH;
    const dist0 = (8.6 + 5.5 * k) / zoom;
    const h0 = 3.4 + 2.4 * k;
    // Yükseklik açısı: varsayılan bakış + kullanıcının dikey yörüngesi (pitch, radyan); tepe/taban kesilir.
    const radius = Math.hypot(dist0, h0);
    const elev = THREE.MathUtils.clamp(Math.atan2(h0, dist0) + pitch, PITCH_MIN, PITCH_MAX);
    const dist = Math.cos(elev) * radius;
    const h = Math.sin(elev) * radius;
    // Görüntü kaydırma: çekirdek odak alanının ortasına (biraz yukarısına) gelir; kanvas tüm pencereyi kaplasa da.
    const fcx = focus ? focus.x + fw / 2 : cssW / 2;
    const fcy = focus ? focus.y + fh / 2 : cssH / 2;
    camera.setViewOffset(cssW, cssH, cssW / 2 - fcx, cssH / 2 - fcy + fh * (0.07 + 0.1 * k), cssW, cssH);
    camera.position.set(Math.sin(yaw) * dist, h, Math.cos(yaw) * dist);
    camera.lookAt(target);
    camera.updateProjectionMatrix();
  }

  // -- döngü --
  let reduced = false;
  let paused = false;
  let dirty = true;
  let pointerX = 0;
  let pointerY = 0;
  let alert = 0;
  let alertShown = 0;
  let sceneTime = 0;
  let yawS: Spring = { value: 0, velocity: 0 };
  let pitchS: Spring = { value: 0, velocity: 0 };
  let userYaw = 0;
  let userPitch = 0;
  let logoKey = "";
  let logoGen = 0;
  let spinVel = 0.12;
  let repel = 0;
  let repelVel = 0;
  let ptrHit = false;
  let pointerInside = false;
  let waveT = -1;
  let press = false;
  const localRay = new THREE.Ray();
  const invGroup = new THREE.Matrix4();
  const ray = new THREE.Raycaster();
  const ndc = new THREE.Vector2();
  const sphereWorld = new THREE.Sphere();
  const hitW = new THREE.Vector3();
  const hitLocal = new THREE.Vector3();
  let zoomTarget = 1;
  let zoomShown = 1;
  let last = performance.now();
  // Pencere odakta değilken (başka uygulamadayken) en çok ~20 kare/sn çizilir: WebView2 başka pencerelerin altında
  // kalan pencereyi "görünür" sayar, sahne arkada saniyede 60 kare çizip işlemciyi yoruyordu.
  let lastDraw = 0;
  let frameCb: ((anchors: readonly ScreenAnchor[]) => void) | null = null;
  const tmp = new THREE.Vector3();
  const tmp2 = new THREE.Vector3();
  const centerW = new THREE.Vector3();
  const camRight = new THREE.Vector3();
  const toScreen = (v: THREE.Vector3) => {
    tmp.copy(v).project(camera);
    return { x: (tmp.x * 0.5 + 0.5) * cssW, y: (-tmp.y * 0.5 + 0.5) * cssH };
  };

  function anchors(): ScreenAnchor[] {
    brain.updateMatrixWorld();
    brain.getWorldPosition(centerW);
    const camToCenter = camera.position.distanceTo(centerW);
    const out: ScreenAnchor[] = [];
    const push = (key: string, world: THREE.Vector3) => {
      const behind = camera.position.distanceTo(world) > camToCenter + 0.3;
      out.push({ key, ...toScreen(world), behind });
    };
    // Nişangâh: beyin merkezi ve ekrandaki yarıçapı (kameranın sağ yönünde beyin boyu kadar öteki nokta).
    const c = toScreen(centerW);
    camRight.setFromMatrixColumn(camera.matrixWorld, 0);
    tmp2.copy(centerW).addScaledVector(camRight, SPHERE_R * 1.02 * BRAIN_SCALE);
    const e = toScreen(tmp2);
    out.push({ key: "ring", x: c.x, y: c.y, behind: false, r: Math.hypot(e.x - c.x, e.y - c.y) });
    // Çekirdek etiketi kürenin tam üstünde (dönmeden etkilenmesin diye dünya koordinatında).
    push("core", centerW.clone().add(new THREE.Vector3(0, (SPHERE_R + 0.3) * BRAIN_SCALE, 0)));
    nodeLocal.forEach((p, i) => push(nodeKeys[i]!, p.clone().applyMatrix4(brain.matrixWorld)));
    return out;
  }

  resize(width0, height0);
  started = true;

  renderer.setAnimationLoop(() => {
    const now = performance.now();
    if (!document.hasFocus() && now - lastDraw < 50) return;
    lastDraw = now;
    const dt = Math.min(0.1, (now - last) / 1000);
    last = now;
    const timeScale = reduced ? 0.25 : 1;
    const moving = !paused && document.visibilityState !== "hidden";
    if (moving) sceneTime += dt * timeScale;

    const drift = reduced ? 0 : Math.sin(sceneTime * 0.07) * 0.3;
    const parallax = reduced ? 0 : 1;
    yawS = stepSpring(yawS, userYaw + drift + pointerX * 0.22 * parallax, 2.5, dt);
    pitchS = stepSpring(pitchS, userPitch - pointerY * 0.035 * parallax, 2.5, dt);
    alertShown = damp(alertShown, alert, 0.6, dt);
    zoomShown = damp(zoomShown, zoomTarget, 0.12, dt);
    // Küre dönüşü: sürüklemenin verdiği hız ataletle söner, yavaş temel dönüşe iner.
    // Duraklatılınca temel dönüş de durur: hız sıfıra söner ve çizim tamamen kesilir (önceden hız hiç sıfırlanmadığı
    // için duraklatılmış sahne her karede yeniden çiziliyordu).
    spinVel = damp(spinVel, moving ? (reduced ? 0.03 : 0.12) : 0, 0.9, dt);
    // İtme gücü: az sönümlü yay (imleç çekilince noktalar hafifçe sekerek yerine döner).
    repelVel += ((ptrHit ? 1 : 0) - repel) * 70 * dt - repelVel * 9 * dt;
    repel += repelVel * dt;
    const spinning = Math.abs(spinVel) > 1e-3 || Math.abs(repelVel) > 1e-3 || waveT >= 0;
    const settling = Math.abs(yawS.velocity) + Math.abs(pitchS.velocity) > 1e-4 || Math.abs(zoomShown - zoomTarget) > 1e-3 || spinning;
    if (!moving && !settling && !dirty) return;
    dirty = false;

    U.uTime.value = sceneTime;
    U.uSweep.value = (sceneTime * 0.16) % 1;
    finalMat.uniforms.uPointer!.value = pointerX;
    U.uAlert.value = alertShown;
    // Yörünge (projeler) çok yavaş döner; parçacık küresi kendi hızıyla.
    brain.rotation.y = sceneTime * 0.03;
    if (sculpture?.planar()) {
      // Logo pulu kameraya döner (yerel +z kameraya bakar), hafifçe salınır; sürükleme bu sırada döndürmez.
      const face = yawS.value - brain.rotation.y + Math.sin(sceneTime * 0.6) * 0.22;
      const cur = sphereGroup.rotation.y;
      const target = face + Math.round((cur - face) / (Math.PI * 2)) * Math.PI * 2;
      sphereGroup.rotation.y = damp(cur, target, 0.35, dt);
    } else {
      sphereGroup.rotation.y += spinVel * dt;
    }
    sphereGroup.rotation.x = Math.sin(sceneTime * 0.11) * 0.12;
    brain.position.y = BRAIN_Y + Math.sin(sceneTime * 0.5) * 0.04;

    frame(yawS.value, pitchS.value, zoomShown);

    // İmleç ışını küreye değiyor mu? Değdiği nokta kürenin yerel koordinatına çevrilir (itme orada).
    brain.updateMatrixWorld();
    ray.setFromCamera(ndc.set(pointerX, -pointerY), camera);
    sphereWorld.center.setFromMatrixPosition(brain.matrixWorld);
    sphereWorld.radius = SPHERE_R * BRAIN_SCALE * (sculpture ? 1.25 : 1);
    ptrHit = pointerInside && ray.ray.intersectSphere(sphereWorld, hitW) !== null;
    if (sculpture) {
      // Benzetim heykelin yerel koordinatında: imleç ışını oraya çevrilir.
      sphereGroup.updateMatrixWorld();
      localRay.copy(ray.ray).applyMatrix4(invGroup.copy(sphereGroup.matrixWorld).invert());
      localRay.direction.normalize();
      sculpture.step(sceneTime, moving ? dt * timeScale : 0, pointerInside ? localRay : null, press && pointerInside);
    }
    if (ptrHit) {
      sphereGroup.worldToLocal(hitLocal.copy(hitW));
      if (sphereU.uPtr.value.z > 5) sphereU.uPtr.value.copy(hitLocal);
      else sphereU.uPtr.value.lerp(hitLocal, 1 - 2 ** (-dt / 0.05));
    }
    sphereU.uPush.value = repel;
    if (waveT >= 0) {
      waveT += dt;
      if (waveT > 4) waveT = -1;
    }
    sphereU.uWaveT.value = waveT;

    composer.render(dt);
    if (frameCb) frameCb(anchors());
  });

  const onLost = (e: Event) => {
    e.preventDefault();
    renderer.setAnimationLoop(null);
    opts.onLost?.();
  };
  canvas.addEventListener("webglcontextlost", onLost);

  return {
    tier,
    setNodes: (list) => {
      setNodes(list);
      dirty = true;
    },
    nudgeYaw: (d) => {
      // Sürükleme küreyi döndürür; bırakınca hız ataletle söner.
      spinVel = THREE.MathUtils.clamp(spinVel - d * 40, -6, 6);
      dirty = true;
    },
    setLogos: (srcs) => {
      const key = srcs.join("|");
      if (key === logoKey || !sculpture) return;
      logoKey = key;
      const gen = ++logoGen;
      void Promise.all(srcs.map((src) => maskFromSrc(src).catch(() => null))).then((masks) => {
        if (gen !== logoGen) return; // daha yeni liste geldi
        sculpture.setLogos(masks.filter((m): m is LogoMask => m !== null));
        dirty = true;
      });
    },
    orbitBy: (dYaw, dPitch) => {
      userYaw += dYaw;
      // Dikey sınır yay hedefinde de tutulur (yoksa sınırın ötesine itilen değer geri dönerken bekletir).
      userPitch = THREE.MathUtils.clamp(userPitch + dPitch, PITCH_MIN - 0.4, PITCH_MAX - 0.3);
      dirty = true;
    },
    tap: () => {
      if (!ptrHit) return;
      if (sculpture) {
        sculpture.next();
        return;
      }
      sphereU.uWave.value.copy(sphereU.uPtr.value).normalize();
      waveT = 0;
      dirty = true;
    },
    zoomBy: (f) => {
      zoomTarget = Math.min(1.7, Math.max(0.7, zoomTarget * f));
      dirty = true;
    },
    resetView: () => {
      userYaw = 0;
      userPitch = 0;
      zoomTarget = 1;
      dirty = true;
    },
    setFocus: (rect) => {
      focus = rect && rect.w > 0 && rect.h > 0 ? rect : null;
      dirty = true;
    },
    setMotion: (r) => {
      reduced = r;
      U.uFlicker.value = r ? 0 : 1;
      dirty = true;
    },
    setPress: (down) => {
      press = down;
      dirty = true;
    },
    setPaused: (p) => {
      paused = p;
      dirty = true;
    },
    setHighlight: (key) => {
      U.uHighlight.value = key === null ? -1 : nodeKeys.indexOf(key);
      dirty = true;
    },
    setAlert: (level) => {
      alert = Math.min(1, Math.max(0, level));
      dirty = true;
    },
    setPointer: (x, y) => {
      // Kanvas dışındaysa itme olmaz; kamera paralaksı kenarda kalır.
      pointerInside = Math.abs(x) <= 1 && Math.abs(y) <= 1;
      pointerX = THREE.MathUtils.clamp(x, -1, 1);
      pointerY = THREE.MathUtils.clamp(y, -1, 1);
    },
    resize,
    onFrame: (cb) => {
      frameCb = cb;
      dirty = true;
    },
    dispose: () => {
      renderer.setAnimationLoop(null);
      canvas.removeEventListener("webglcontextlost", onLost);
      clearNodes();
      for (const d of disposables) d.dispose();
      bloom.dispose();
      composer.dispose();
      renderer.dispose();
      // Bağlam tarayıcıya hemen geri verilir (olay dinleyicisi yukarıda kaldırıldı, "kayboldu" sayılmaz).
      renderer.forceContextLoss();
    },
  };
}
