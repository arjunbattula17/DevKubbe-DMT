// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Ana sayfanın 3B çekirdek ağı (Faz 66). three.js yalnız bu bileşen açılınca ayrı parça olarak yüklenir.
 * Sahne pencerenin tamamını kaplar (menü ve paneller onun üstünde yüzer); çekirdek `focus` alanının ortasına gelir.
 * Yazılar 3B'ye çizilmez: proje etiketleri, çekirdek etiketi ve nişangâh HTML/SVG'dir ve her karede sahnedeki
 * noktanın ekran konumuna taşınır. Sol tuşla sürükleyince küre döner, sağ tuşla sürükleyince kamera çekirdeğin
 * çevresinde (yatay + dikey) döner, tekerlek yakınlaştırır; imleç parçacıkları iter,
 * basılı tutmak çeker, kısa tıklama sıradaki biçime geçirir.
 */
import { useEffect, useImperativeHandle, useRef, useState, type ReactNode, type Ref } from "react";
import { useNavigate } from "react-router";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import type { SceneTier } from "@/lib/motion";
import type { BrainScene, NodeTone, ScreenAnchor } from "./brainScene";

export interface BrainNode {
  /** Benzersiz anahtar, ör. "p:<proje id>". */
  key: string;
  name: string;
  tone: NodeTone;
  weight: number;
  /** Etiketteki sayı (ölçülmediyse "—"). */
  value?: string;
  /** Etiketin başındaki küçük simge (ör. repo bağlı). */
  badge?: ReactNode;
  to: string;
  title: string;
}

export interface BrainControls {
  zoomBy(factor: number): void;
  resetView(): void;
}

export interface FocusRect {
  x: number;
  y: number;
  w: number;
  h: number;
}

function webglAvailable(): boolean {
  if (typeof window === "undefined" || typeof window.WebGL2RenderingContext === "undefined") return false;
  try {
    return Boolean(document.createElement("canvas").getContext("webgl2"));
  } catch {
    return false;
  }
}

export type BrainState = "loading" | "ready" | "failed" | "off";

export function BrainView({ nodes, alert, reduced, paused, core, focus, logos, tier, onState, ref }: {
  nodes: readonly BrainNode[];
  alert: number;
  reduced: boolean;
  /** Animasyon kalitesinin 3B kademe üst sınırı (lib/motion `sceneTierFor`): `null` sahne hiç kurulmaz (Kapalı),
   * `undefined` donanım seçer. Değişince sahne yeniden kurulur. */
  tier?: SceneTier | null;
  paused: boolean;
  /** Çekirdeğin üstünde duran etiket. */
  core: ReactNode;
  /** Çekirdeğin ortalanacağı alan (pencere içinde, CSS pikseli). */
  focus: FocusRect | null;
  /** Proje logoları (görsel veri adresleri); çekirdek küre ve kubbeden sonra bunları parçacıklarla çizer. */
  logos?: readonly string[];
  /** Sahne durumu değişince çağrılır: sahne yokken (Kapalı, WebGL yok) sahne denetimleri gizlensin diye. */
  onState?: (state: BrainState) => void;
  ref?: Ref<BrainControls>;
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const sceneRef = useRef<BrainScene | null>(null);
  const labelsRef = useRef<HTMLDivElement>(null);
  const [state, setState] = useState<BrainState>("loading");
  const navigate = useNavigate();
  useEffect(() => onState?.(state), [state, onState]);

  useImperativeHandle(ref, () => ({
    zoomBy: (f: number) => sceneRef.current?.zoomBy(f),
    resetView: () => sceneRef.current?.resetView(),
  }), []);

  // Sahneyi kur / at. three.js tembel yüklenir; WebGL yoksa paneller çalışmaya devam eder.
  useEffect(() => {
    const canvas = canvasRef.current;
    if (tier === null) {
      // Animasyon kalitesi "Kapalı": WebGL bağlamı açılmaz, ekran kartı boşta kalır.
      setState("off");
      return;
    }
    if (!canvas || !webglAvailable()) {
      setState("failed");
      return;
    }
    setState("loading");
    let cancelled = false;
    let ro: ResizeObserver | null = null;
    let drag: { id: number; x: number; moved: number; at: number } | null = null;
    // Sağ tuşla sürükleme: kamera çekirdeğin çevresinde serbestçe döner (sol tuş küreyi döndürür).
    let orbit: { id: number; x: number; y: number } | null = null;
    const onPointer = (e: PointerEvent) => {
      const r = canvas.getBoundingClientRect();
      if (!r.width || !r.height) return;
      const x = ((e.clientX - r.left) / r.width) * 2 - 1;
      const y = ((e.clientY - r.top) / r.height) * 2 - 1;
      sceneRef.current?.setPointer(x, y);
      if (orbit && e.pointerId === orbit.id) {
        sceneRef.current?.orbitBy(-(e.clientX - orbit.x) * 0.006, (e.clientY - orbit.y) * 0.005);
        orbit.x = e.clientX;
        orbit.y = e.clientY;
      }
      if (drag && e.pointerId === drag.id) {
        sceneRef.current?.nudgeYaw(-(e.clientX - drag.x) * 0.006);
        drag.moved += Math.abs(e.clientX - drag.x);
        drag.x = e.clientX;
        if (drag.moved >= 4) sceneRef.current?.setPress(false); // sürükleme döndürür, çekmez
      }
    };
    const onLeave = (e: PointerEvent) => {
      if (!e.relatedTarget) sceneRef.current?.setPointer(9, 9); // imleç pencereden çıktı
    };
    const onDown = (e: PointerEvent) => {
      if (e.button === 2) {
        orbit = { id: e.pointerId, x: e.clientX, y: e.clientY };
        canvas.setPointerCapture(e.pointerId);
        canvas.dataset.dragging = "true";
        return;
      }
      if (e.button !== 0) return;
      drag = { id: e.pointerId, x: e.clientX, moved: 0, at: performance.now() };
      canvas.setPointerCapture(e.pointerId);
      canvas.dataset.dragging = "true";
      sceneRef.current?.setPress(true);
    };
    const onUp = (e: PointerEvent) => {
      if (orbit?.id === e.pointerId) {
        orbit = null;
        if (!drag) delete canvas.dataset.dragging;
        return;
      }
      if (drag?.id !== e.pointerId) return;
      // Sürüklemeden bırakılan kısa tıklama sıradaki biçime geçirir; basılı tutmak çeker.
      sceneRef.current?.setPress(false);
      if (drag.moved < 4 && performance.now() - drag.at < 300) sceneRef.current?.tap();
      drag = null;
      delete canvas.dataset.dragging;
    };
    const onMenu = (e: MouseEvent) => e.preventDefault(); // sağ tık kamerayı döndürür, menü açılmaz
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      sceneRef.current?.zoomBy(Math.exp(-e.deltaY * 0.0012));
    };
    void import("./brainScene")
      .then(({ createBrainScene }) => {
        if (cancelled) return;
        const scene = createBrainScene(canvas, { onLost: () => setState("failed"), maxTier: tier });
        sceneRef.current = scene;
        scene.onFrame((anchors: readonly ScreenAnchor[]) => {
          const root = labelsRef.current;
          if (!root) return;
          const els = new Map<string, HTMLElement>();
          for (const el of root.querySelectorAll<HTMLElement>("[data-anchor]")) els.set(el.dataset.anchor ?? "", el);
          for (const a of anchors) {
            const el = els.get(a.key);
            if (!el) continue;
            el.style.transform = `translate3d(${a.x.toFixed(1)}px, ${a.y.toFixed(1)}px, 0)`;
            el.dataset.behind = a.behind ? "true" : "false";
            if (a.r !== undefined) el.style.setProperty("--ring", `${(a.r * 2.5).toFixed(1)}px`);
          }
        });
        ro = new ResizeObserver(() => scene.resize(canvas.clientWidth, canvas.clientHeight));
        ro.observe(canvas);
        window.addEventListener("pointermove", onPointer, { passive: true });
        document.addEventListener("pointerout", onLeave);
        canvas.addEventListener("pointerdown", onDown);
        window.addEventListener("pointerup", onUp);
        window.addEventListener("pointercancel", onUp);
        canvas.addEventListener("wheel", onWheel, { passive: false });
        canvas.addEventListener("contextmenu", onMenu);
        setState("ready");
      })
      .catch(() => {
        if (!cancelled) setState("failed");
      });
    return () => {
      cancelled = true;
      ro?.disconnect();
      window.removeEventListener("pointermove", onPointer);
      document.removeEventListener("pointerout", onLeave);
      canvas.removeEventListener("pointerdown", onDown);
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", onUp);
      canvas.removeEventListener("wheel", onWheel);
      canvas.removeEventListener("contextmenu", onMenu);
      sceneRef.current?.dispose();
      sceneRef.current = null;
    };
  }, [tier]);

  useEffect(() => {
    sceneRef.current?.setNodes(nodes.map(({ key, tone, weight }) => ({ key, ring: "outer" as const, tone, weight })));
  }, [nodes, state]);
  useEffect(() => sceneRef.current?.setMotion(reduced), [reduced, state]);
  useEffect(() => sceneRef.current?.setPaused(paused), [paused, state]);
  useEffect(() => sceneRef.current?.setAlert(alert), [alert, state]);
  useEffect(() => sceneRef.current?.setFocus(focus), [focus, state]);
  useEffect(() => sceneRef.current?.setLogos(logos ?? []), [logos, state]);

  const highlight = (key: string | null) => sceneRef.current?.setHighlight(key);

  return (
    <div className="hud-scene" data-state={state}>
      {/* Kademe değişince yeni tuval: WebGL bağlam öznitelikleri (ör. kenar yumuşatma) ilk kurulumdan kalmasın. Kapalı'da
          tuval hiç çizilmez. */}
      {tier !== null && <canvas key={String(tier)} ref={canvasRef} className="hud-canvas" role="img" aria-label={tr.hud.sceneLabel} />}
      {/* Not, çekirdeğin duracağı alanın (focus) ortasında: pencerenin ortası sol paneller ve açıklamayla çakışıyordu. */}
      {(state === "failed" || state === "off") && (
        <div className="hud-nogpu" style={focus ? { left: focus.x + focus.w / 2, top: focus.y + focus.h * 0.5 } : undefined}>
          {state === "off" ? tr.hud.sceneOff : tr.hud.noGpu}
        </div>
      )}
      {state === "ready" && (
        <div ref={labelsRef} className="hud-labels">
          {/* Çekirdeği çevreleyen nişangâh: dönen ölçek, parçalı yaylar, iç kesikli halka. */}
          <div data-anchor="ring" className="hud-anchor">
            <svg className="hud-reticle" viewBox="0 0 200 200" aria-hidden>
              <circle className="hud-ret-ticks" cx="100" cy="100" r="96" />
              <g className="hud-ret-arcs">
                <circle className="hud-ret-arc" cx="100" cy="100" r="90" />
                <circle className="hud-ret-arc hud-ret-arc-2" cx="100" cy="100" r="90" />
              </g>
              <circle className="hud-ret-inner" cx="100" cy="100" r="82" />
              <path className="hud-ret-mark" d="M100 2 v8 M100 190 v8 M2 100 h8 M190 100 h8" />
            </svg>
          </div>
          <div data-anchor="core" className="hud-anchor">
            <div className="hud-core-label">{core}</div>
          </div>
          {nodes.map((n) => (
            <div key={n.key} data-anchor={n.key} className="hud-anchor">
              <button
                type="button"
                className={cn("hud-node-label", `hud-tone-${n.tone}`)}
                title={n.title}
                onClick={() => navigate(n.to)}
                onMouseEnter={() => highlight(n.key)}
                onMouseLeave={() => highlight(null)}
                onFocus={() => highlight(n.key)}
                onBlur={() => highlight(null)}
              >
                <i aria-hidden className="hud-node-chip" />
                {n.badge}
                <span className="hud-node-name">{n.name}</span>
                {n.value !== undefined && <span className="hud-node-value">{n.value}</span>}
                <i aria-hidden className="hud-node-state" />
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
