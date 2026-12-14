// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Ana sayfa çekirdeği: GPU'da benzetimi yapılan parçacık heykeli. Parçacıklar sırayla küre ve kubbe biçimine,
 * ardından (varsa) her projenin logosuna toplanır (`setLogos`; logo projenin kendi deposundan bulunur, düz bir pul
 * olarak çizilir); aralarda kıvrım gürültüsü (curl noise) akıntısında dağılır. Projesi/logosu olmayanda yalnız küre ve
 * kubbe döner. İmleç akışı iter, basılı tutmak parçacıkları kütle çekimi gibi imlece çeker.
 *
 * Görsel fikir: appcode.solutions "Particle Sculpture" vitrini (kodu yayımlanmamış; buradaki benzetim, biçimler ve
 * gölgelendiriciler bu proje için yeniden yazıldı). Simplex gürültüsü: Ashima Arts / Stefan Gustavson, MIT lisansı.
 *
 * Konum ve hız kayan noktalı dokularda tutulur (GPUComputationRenderer); CPU her karede yalnız birkaç uniform yazar.
 * Kayan noktalı dokuya çizim desteklenmiyorsa `createSculpture` null döner ve sahne eski nokta küresine düşer.
 * Biçimler tohumlu rastgelelikle üretilir: her açılışta aynı görünür. Yazı 3B'ye çizilmez (kelime biçimi yok); logo
 * yalnız projenin kendi görselidir.
 */
import * as THREE from "three";
import { GPUComputationRenderer, type Variable } from "three/addons/misc/GPUComputationRenderer.js";

export interface Sculpture {
  readonly points: THREE.Points;
  /**
   * Bir benzetim adımı. `time`: sahne zamanı (azaltılmış harekette yavaşlar); `dt`: bu karenin benzetim süresi.
   * `ray`: imleç ışını heykelin yerel koordinatında (yoksa null); `press`: basılı tutuluyor.
   */
  step(time: number, dt: number, ray: THREE.Ray | null, press: boolean): void;
  /** Sıradaki biçime hemen geç (tıklama). */
  next(): void;
  /** Proje logoları (sırayla küre ve kubbeden sonra gelir); boş liste: yalnız küre + kubbe. */
  setLogos(logos: readonly LogoMask[]): void;
  /** Şu an düz bir logo biçiminde duruyor mu (sahne pulu kameraya çevirir). */
  planar(): boolean;
  dispose(): void;
}

// ---- biçimler (yerel birim; çekirdek yarıçapı ~1, yörünge halkası 1.55'te başlar) ----------------------------------

type Rand = () => number;

function gauss(rnd: Rand): number {
  const u = Math.max(1e-6, rnd());
  return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * rnd());
}

function onSphere(rnd: Rand, r: number): [number, number, number] {
  const y = rnd() * 2 - 1;
  const t = rnd() * Math.PI * 2;
  const s = Math.sqrt(1 - y * y);
  return [Math.cos(t) * s * r, y * r, Math.sin(t) * s * r];
}

type ShapeFn = (i: number, rnd: Rand) => [number, number, number];

const SHAPES: readonly ShapeFn[] = [
  // Küre: ince kabuk.
  (_i, rnd) => onSphere(rnd, 1.0 - rnd() * rnd() * 0.08),
  // Kubbe (DevKubbe): yarım küre kabuk, kaburgalar, kasnak, taban halkası ve alem.
  (_i, rnd) => {
    const k = rnd();
    const R = 1.0;
    const base = -0.4;
    if (k < 0.5) {
      const [x, y, z] = onSphere(rnd, R);
      return [x, Math.abs(y) + base, z];
    }
    if (k < 0.68) {
      const rib = Math.floor(rnd() * 12);
      const a = (rib / 12) * Math.PI * 2;
      const phi = rnd() * Math.PI * 0.5;
      const rr = R * 1.015;
      return [Math.cos(a) * Math.cos(phi) * rr, Math.sin(phi) * rr + base, Math.sin(a) * Math.cos(phi) * rr];
    }
    if (k < 0.86) {
      const a = rnd() * Math.PI * 2;
      // Kasnak: pencere aralıkları boş kalır.
      let y = base - rnd() * 0.32;
      const win = Math.floor((a / (Math.PI * 2)) * 16);
      if (((a / (Math.PI * 2)) * 16 - win > 0.35) && y < base - 0.08 && y > base - 0.26) y = base - (rnd() < 0.5 ? 0.04 : 0.29);
      return [Math.cos(a) * R, y, Math.sin(a) * R];
    }
    if (k < 0.97) {
      const a = rnd() * Math.PI * 2;
      const rr = R * (1.05 + rnd() * 0.18);
      return [Math.cos(a) * rr, base - 0.34, Math.sin(a) * rr];
    }
    const h = rnd();
    const [x, , z] = onSphere(rnd, 0.025 + (1 - h) * 0.03);
    return [x, base + R + h * 0.28, z];
  },
];

/** Logo maskesi: `w`×`h` ızgarada mürekkep (logo) pikselleri, satır-sütun dizini (y * w + x). */
export interface LogoMask {
  w: number;
  h: number;
  ink: Uint32Array;
}

/** Logo pulu: en uzun kenar 2.1 birim, iki ince katman (önden ve arkadan okunur), hafif derinlik. */
function logoPoint(m: LogoMask, rnd: Rand): [number, number, number] {
  const idx = m.ink[Math.floor(rnd() * m.ink.length)] ?? 0;
  const px = (idx % m.w) + rnd();
  const py = Math.floor(idx / m.w) + rnd();
  const k = 2.1 / Math.max(m.w, m.h);
  const z = (rnd() < 0.5 ? 0.05 : -0.05) + gauss(rnd) * 0.018;
  return [(px - m.w / 2) * k, -(py - m.h / 2) * k, z];
}

// ---- gölgelendiriciler ----------------------------------------------------------------------------------------------

const NOISE = /* glsl */ `
vec4 permute(vec4 x){ return mod(((x * 34.0) + 1.0) * x, 289.0); }
vec4 taylorInvSqrt(vec4 r){ return 1.79284291400159 - 0.85373472095314 * r; }
float snoise(vec3 v){
  const vec2 C = vec2(1.0 / 6.0, 1.0 / 3.0);
  const vec4 D = vec4(0.0, 0.5, 1.0, 2.0);
  vec3 i = floor(v + dot(v, C.yyy));
  vec3 x0 = v - i + dot(i, C.xxx);
  vec3 g = step(x0.yzx, x0.xyz);
  vec3 l = 1.0 - g;
  vec3 i1 = min(g.xyz, l.zxy);
  vec3 i2 = max(g.xyz, l.zxy);
  vec3 x1 = x0 - i1 + C.xxx;
  vec3 x2 = x0 - i2 + C.yyy;
  vec3 x3 = x0 - D.yyy;
  i = mod(i, 289.0);
  vec4 p = permute(permute(permute(i.z + vec4(0.0, i1.z, i2.z, 1.0)) + i.y + vec4(0.0, i1.y, i2.y, 1.0)) + i.x + vec4(0.0, i1.x, i2.x, 1.0));
  vec3 ns = (1.0 / 7.0) * D.wyz - D.xzx;
  vec4 j = p - 49.0 * floor(p * ns.z * ns.z);
  vec4 x_ = floor(j * ns.z);
  vec4 y_ = floor(j - 7.0 * x_);
  vec4 x = x_ * ns.x + ns.yyyy;
  vec4 y = y_ * ns.x + ns.yyyy;
  vec4 h = 1.0 - abs(x) - abs(y);
  vec4 b0 = vec4(x.xy, y.xy);
  vec4 b1 = vec4(x.zw, y.zw);
  vec4 s0 = floor(b0) * 2.0 + 1.0;
  vec4 s1 = floor(b1) * 2.0 + 1.0;
  vec4 sh = -step(h, vec4(0.0));
  vec4 a0 = b0.xzyw + s0.xzyw * sh.xxyy;
  vec4 a1 = b1.xzyw + s1.xzyw * sh.zzww;
  vec3 p0 = vec3(a0.xy, h.x);
  vec3 p1 = vec3(a0.zw, h.y);
  vec3 p2 = vec3(a1.xy, h.z);
  vec3 p3 = vec3(a1.zw, h.w);
  vec4 norm = taylorInvSqrt(vec4(dot(p0, p0), dot(p1, p1), dot(p2, p2), dot(p3, p3)));
  p0 *= norm.x; p1 *= norm.y; p2 *= norm.z; p3 *= norm.w;
  vec4 m = max(0.6 - vec4(dot(x0, x0), dot(x1, x1), dot(x2, x2), dot(x3, x3)), 0.0);
  m = m * m;
  return 42.0 * dot(m * m, vec4(dot(p0, x0), dot(p1, x1), dot(p2, x2), dot(p3, x3)));
}
vec3 noise3(vec3 x){
  return vec3(snoise(x), snoise(vec3(x.y - 19.1, x.z + 33.4, x.x + 47.2)), snoise(vec3(x.z + 74.2, x.x - 124.5, x.y + 99.4)));
}
vec3 curlNoise(vec3 p){
  const float e = 0.1;
  vec3 dx = vec3(e, 0.0, 0.0); vec3 dy = vec3(0.0, e, 0.0); vec3 dz = vec3(0.0, 0.0, e);
  vec3 x0 = noise3(p - dx); vec3 x1 = noise3(p + dx);
  vec3 y0 = noise3(p - dy); vec3 y1 = noise3(p + dy);
  vec3 z0 = noise3(p - dz); vec3 z1 = noise3(p + dz);
  return vec3(y1.z - y0.z - z1.y + z0.y, z1.x - z0.x - x1.z + x0.z, x1.y - x0.y - y1.x + y0.x) / (2.0 * e);
}`;

// Hız: hedef biçime yay, dağılma evresinde kıvrım akıntısı, imleç itmesi ve basılı tutunca çekim.
const VEL_FRAG = /* glsl */ `
uniform float uDt; uniform float uTime; uniform float uChaos; uniform float uStiff;
uniform float uPush; uniform float uPull;
uniform vec3 uRayO; uniform vec3 uRayD; uniform vec3 uGrav;
uniform sampler2D tTarget;
${NOISE}
void main(){
  vec2 uv = gl_FragCoord.xy / resolution.xy;
  vec4 P = texture2D(texturePosition, uv);
  vec3 p = P.xyz; float seed = P.w;
  vec3 v = texture2D(textureVelocity, uv).xyz;
  vec3 tgt = texture2D(tTarget, uv).xyz;
  float hold = 1.0 - uChaos;
  // Yay: parçacıklar farklı sertlikte, kademeli varır.
  vec3 acc = (tgt - p) * uStiff * mix(0.3, 1.0, seed) * hold;
  // Duruşta hafif kıpırtı.
  acc += vec3(sin(p.y * 7.0 + uTime * 1.3 + seed * 20.0), sin(p.z * 7.0 + uTime * 1.1 + seed * 13.0),
              sin(p.x * 7.0 + uTime * 1.7 + seed * 7.0)) * 0.06 * hold;
  if (uChaos > 0.002) {
    acc += curlNoise(p * 1.1 + vec3(0.0, uTime * 0.12, uTime * 0.07)) * 0.75 * uChaos;
    acc -= p * smoothstep(0.85, 1.4, length(p)) * 4.5 * uChaos;
  }
  // İtme: imleç ışınından dik yönde dışa.
  vec3 rel = p - uRayO;
  vec3 away = rel - uRayD * dot(rel, uRayD);
  float d2 = dot(away, away);
  acc += away * inversesqrt(d2 + 1e-6) * exp(-d2 / 0.045) * 14.0 * uPush;
  // Çekim: ışının merkeze en yakın noktasına doğru (yakında yumuşatılmış ters kare).
  vec3 g = uGrav - p;
  float gd2 = dot(g, g);
  acc += g * inversesqrt(gd2 + 1e-4) * min(1.4 / (gd2 + 0.05), 24.0) * uPull;
  v += acc * uDt;
  v *= exp(-mix(3.0, 1.1, uChaos) * uDt);
  float s = length(v);
  if (s > 5.0) v *= 5.0 / s;
  gl_FragColor = vec4(v, 1.0);
}`;

const POS_FRAG = /* glsl */ `
uniform float uDt;
void main(){
  vec2 uv = gl_FragCoord.xy / resolution.xy;
  vec4 P = texture2D(texturePosition, uv);
  vec3 v = texture2D(textureVelocity, uv).xyz;
  gl_FragColor = vec4(P.xyz + v * uDt, P.w);
}`;

const DRAW_VERT = /* glsl */ `
attribute vec2 aRef;
uniform sampler2D tPos; uniform sampler2D tVel;
uniform float uScale; uniform float uSize; uniform float uGain; uniform float uAlert;
uniform vec3 uDeep; uniform vec3 uLight; uniform vec3 uCyan; uniform vec3 uHot;
varying vec3 vColor;
void main(){
  vec4 P = texture2D(tPos, aRef);
  float speed = length(texture2D(tVel, aRef).xyz);
  vec4 mv = modelViewMatrix * vec4(P.xyz, 1.0);
  float t = clamp(speed * 0.45, 0.0, 1.0);
  vec3 c = mix(uDeep, uLight, P.w * 0.7 + 0.15);
  c = mix(c, uCyan, smoothstep(0.12, 0.7, t));
  c = mix(c, vec3(1.0), smoothstep(0.7, 1.0, t) * 0.55);
  c = mix(c, uHot, uAlert * 0.25 * step(0.85, P.w));
  float fog = smoothstep(15.0, 6.0, -mv.z);
  vColor = c * uGain * fog * (1.0 + t * 0.6);
  gl_PointSize = max(uSize * (0.7 + P.w * 0.6) * uScale / -mv.z, 1.0);
  gl_Position = projectionMatrix * mv;
}`;

const DRAW_FRAG = /* glsl */ `
varying vec3 vColor;
void main(){
  float r = length(gl_PointCoord - 0.5) * 2.0;
  if (r > 1.0) discard;
  gl_FragColor = vec4(vColor * (1.0 - r * r), 1.0);
}`;

// ---- kurulum --------------------------------------------------------------------------------------------------------

/** Biçimde kalma ve dağılma süreleri (saniye, sahne zamanı). */
const HOLD = 8.5;
const DISSOLVE = 2.8;

export function createSculpture(
  renderer: THREE.WebGLRenderer,
  opts: { size: number; scale: { value: number }; alert: { value: number }; seed: () => number },
): Sculpture | null {
  const gl = renderer.getContext();
  if (!(typeof WebGL2RenderingContext !== "undefined" && gl instanceof WebGL2RenderingContext)) return null;
  if (!renderer.extensions.has("EXT_color_buffer_float")) return null;
  if (renderer.capabilities.maxVertexTextures < 2) return null;

  const W = opts.size;
  const H = opts.size;
  const n = W * H;
  const rnd = opts.seed;
  const gpu = new GPUComputationRenderer(W, H, renderer);

  const pos0 = gpu.createTexture();
  const vel0 = gpu.createTexture();
  const pd = pos0.image.data as Float32Array;
  for (let i = 0; i < n; i++) {
    // Açılış: geniş bir buluttan ilk biçime toplanır.
    const [x, y, z] = onSphere(rnd, 1.6 + rnd() * 1.4);
    pd.set([x, y, z, rnd()], i * 4);
  }
  const makeTarget = (fn: ShapeFn) => {
    const tex = gpu.createTexture();
    const d = tex.image.data as Float32Array;
    for (let i = 0; i < n; i++) {
      const [x, y, z] = fn(i, rnd);
      d.set([x, y, z, 1], i * 4);
    }
    tex.needsUpdate = true;
    return tex;
  };
  const base = SHAPES.map(makeTarget);
  let logoTargets: THREE.DataTexture[] = [];
  let targets: THREE.DataTexture[] = [...base];

  const posVar: Variable = gpu.addVariable("texturePosition", POS_FRAG, pos0);
  const velVar: Variable = gpu.addVariable("textureVelocity", VEL_FRAG, vel0);
  gpu.setVariableDependencies(posVar, [posVar, velVar]);
  gpu.setVariableDependencies(velVar, [posVar, velVar]);
  const vu = {
    uDt: { value: 0 },
    uTime: { value: 0 },
    uChaos: { value: 0 },
    uStiff: { value: 9 },
    uPush: { value: 0 },
    uPull: { value: 0 },
    uRayO: { value: new THREE.Vector3(0, 0, 50) },
    uRayD: { value: new THREE.Vector3(0, 0, -1) },
    uGrav: { value: new THREE.Vector3() },
    tTarget: { value: targets[0]! as THREE.Texture },
  };
  Object.assign(velVar.material.uniforms, vu);
  const pu = { uDt: vu.uDt };
  Object.assign(posVar.material.uniforms, pu);
  const err = gpu.init();
  if (err) {
    gpu.dispose();
    for (const t of base) t.dispose();
    return null;
  }

  const refs = new Float32Array(n * 2);
  for (let i = 0; i < n; i++) refs.set([((i % W) + 0.5) / W, (Math.floor(i / W) + 0.5) / H], i * 2);
  const geom = new THREE.BufferGeometry();
  geom.setAttribute("position", new THREE.Float32BufferAttribute(new Float32Array(n * 3), 3));
  geom.setAttribute("aRef", new THREE.Float32BufferAttribute(refs, 2));
  // Yoğunluk arttıkça tek parçacık sönükleşir (ışıma patlamasın).
  const gain = 0.34 * Math.pow(16384 / n, 0.85);
  const mat = new THREE.ShaderMaterial({
    vertexShader: DRAW_VERT,
    fragmentShader: DRAW_FRAG,
    uniforms: {
      tPos: { value: null },
      tVel: { value: null },
      uScale: opts.scale,
      uAlert: opts.alert,
      uSize: { value: 0.012 },
      uGain: { value: gain },
      uDeep: { value: new THREE.Color(0x4a3cff) },
      uLight: { value: new THREE.Color(0xc4b5ff) },
      uCyan: { value: new THREE.Color(0x19f0ff) },
      uHot: { value: new THREE.Color(0xff2b55) },
    },
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
  });
  const points = new THREE.Points(geom, mat);
  points.frustumCulled = false;

  let shape = 0;
  let phaseStart = 0;
  let lastTime = 0;
  let chaos = 0;
  let push = 0;
  let pull = 0;
  const grav = new THREE.Vector3();

  const ease = (cur: number, target: number, halfLife: number, dt: number) => target + (cur - target) * 2 ** (-dt / halfLife);

  return {
    points,
    next() {
      // Doğrudan dağılma evresine atla; ardından sıradaki biçim.
      phaseStart = lastTime - HOLD;
    },
    setLogos(logos) {
      const old = logoTargets;
      logoTargets = logos.filter((m) => m.ink.length > 0).map((m) => makeTarget((_i, r) => logoPoint(m, r)));
      targets = [...base, ...logoTargets];
      if (shape >= targets.length) {
        shape = 0;
        phaseStart = lastTime - HOLD; // gösterilen logo kalktı: dağılıp baştan
      }
      vu.tTarget.value = targets[shape]!;
      for (const t of old) t.dispose();
    },
    planar() {
      return shape >= base.length && lastTime - phaseStart < HOLD;
    },
    step(time, dt, ray, press) {
      lastTime = time;
      let phase = time - phaseStart;
      if (phase >= HOLD + DISSOLVE) {
        shape = (shape + 1) % targets.length;
        phaseStart = time;
        phase = 0;
        vu.tTarget.value = targets[shape]!;
      }
      const dissolving = phase >= HOLD;
      const wdt = Math.max(dt, 1e-3);
      chaos = ease(chaos, dissolving ? 1 : 0, dissolving ? 0.35 : 0.45, wdt);
      push = ease(push, ray && !press ? 1 : 0, 0.08, wdt);
      pull = ease(pull, ray && press ? 1 : 0, 0.12, wdt);
      if (dt <= 0) return;
      if (ray) {
        vu.uRayO.value.copy(ray.origin);
        vu.uRayD.value.copy(ray.direction);
        ray.closestPointToPoint(grav.set(0, 0, 0), grav);
        vu.uGrav.value.copy(grav);
      }
      vu.uTime.value = time;
      vu.uChaos.value = chaos;
      vu.uPush.value = push;
      vu.uPull.value = pull;
      // Uzun kareyi alt adımlara böl (yay kararlı kalsın).
      const steps = Math.min(4, Math.ceil(dt / (1 / 60)));
      vu.uDt.value = dt / steps;
      for (let s = 0; s < steps; s++) gpu.compute();
      mat.uniforms.tPos!.value = gpu.getCurrentRenderTarget(posVar).texture;
      mat.uniforms.tVel!.value = gpu.getCurrentRenderTarget(velVar).texture;
    },
    dispose() {
      geom.dispose();
      mat.dispose();
      for (const t of [...base, ...logoTargets]) t.dispose();
      gpu.dispose();
    },
  };
}
