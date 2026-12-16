// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Genel Bakış paneli: başlıkta aç/kapat düğmesi, iç kenarında boyutlandırma tutamağı. Kapalı panelin içeriği hiç
 * çizilmez (DOM ve çizim yükü yok). Sürükleme `requestAnimationFrame` ile yalnız sahnenin CSS değişkenini yazar;
 * React durumu bırakınca bir kez güncellenir.
 */
import { ChevronDown, ChevronLeft, ChevronRight, ChevronUp } from "lucide-react";
import { useRef, type CSSProperties, type KeyboardEvent, type PointerEvent, type ReactNode, type RefObject } from "react";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { clampSize, CSS_VAR, KEY_STEP, MIN_SIZE, type DockKey, type DockState } from "./panelLayout";

const k = tr.hud.dock;

interface DragState { pointer: number; start: number; startSize: number; stageSize: number; size: number; raf: number }

export function Dock({ dock, className, title, aside, label, delay = 0, state, onToggle, onResize, stageRef, children }: {
  dock: DockKey;
  className: string;
  title: ReactNode;
  aside?: ReactNode;
  label: string;
  delay?: number;
  state: DockState;
  onToggle: () => void;
  onResize: (size: number | null) => void;
  stageRef: RefObject<HTMLDivElement | null>;
  children: ReactNode;
}) {
  const panelRef = useRef<HTMLElement>(null);
  const drag = useRef<DragState | null>(null);
  const vertical = dock === "bottom";
  const open = state.open;

  const stageSize = () => {
    const stage = stageRef.current;
    return stage ? (vertical ? stage.clientHeight : stage.clientWidth) : 0;
  };
  const currentSize = () => {
    const panel = panelRef.current;
    return panel ? (vertical ? panel.offsetHeight : panel.offsetWidth) : MIN_SIZE[dock];
  };
  const apply = (size: number) => stageRef.current?.style.setProperty(CSS_VAR[dock], `${size}px`);

  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    e.preventDefault();
    e.currentTarget.setPointerCapture(e.pointerId);
    const size = currentSize();
    drag.current = { pointer: e.pointerId, start: vertical ? e.clientY : e.clientX, startSize: size, stageSize: stageSize(), size, raf: 0 };
    if (stageRef.current) stageRef.current.dataset.resizing = dock;
  };
  const onPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    if (!d || d.pointer !== e.pointerId) return;
    const pos = vertical ? e.clientY : e.clientX;
    // Sol panel sağa, sağ panel sola, alt panel yukarı çekilince büyür.
    const delta = dock === "left" ? pos - d.start : d.start - pos;
    d.size = clampSize(dock, d.startSize + delta, d.stageSize);
    if (!d.raf) {
      d.raf = window.requestAnimationFrame(() => {
        if (!drag.current) return;
        drag.current.raf = 0;
        apply(drag.current.size);
      });
    }
  };
  const endDrag = (e: PointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    if (!d || d.pointer !== e.pointerId) return;
    drag.current = null;
    if (d.raf) window.cancelAnimationFrame(d.raf);
    if (e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId);
    if (stageRef.current) delete stageRef.current.dataset.resizing;
    if (d.size !== d.startSize) {
      apply(d.size);
      onResize(d.size);
    }
  };
  const reset = () => {
    stageRef.current?.style.removeProperty(CSS_VAR[dock]);
    onResize(null);
  };
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const grow = vertical ? "ArrowUp" : dock === "left" ? "ArrowRight" : "ArrowLeft";
    const shrink = vertical ? "ArrowDown" : dock === "left" ? "ArrowLeft" : "ArrowRight";
    if (e.key === "Home") {
      e.preventDefault();
      reset();
      return;
    }
    if (e.key !== grow && e.key !== shrink) return;
    e.preventDefault();
    const size = clampSize(dock, currentSize() + (e.key === grow ? KEY_STEP : -KEY_STEP), stageSize());
    apply(size);
    onResize(size);
  };

  const ToggleIcon = vertical ? (open ? ChevronDown : ChevronUp)
    : dock === "left" ? (open ? ChevronLeft : ChevronRight)
      : (open ? ChevronRight : ChevronLeft);
  const toggleLabel = open ? k.collapse(label) : k.expand(label);

  return (
    <section
      ref={panelRef}
      className={cn("hud-panel hud-dock", className)}
      data-dock={dock}
      data-open={open ? "true" : "false"}
      data-sized={state.size !== null ? "true" : undefined}
      style={{ "--hud-delay": `${delay}ms` } as CSSProperties}
      aria-label={label}
    >
      <h2 className="hud-h2 hud-dock-head">
        <span className="hud-dock-title">{title}</span>
        {open && aside && <small>{aside}</small>}
        <button type="button" className="hud-dock-toggle" title={toggleLabel} aria-label={toggleLabel} aria-expanded={open} onClick={onToggle}>
          <ToggleIcon className="size-3.5" />
        </button>
      </h2>
      {open && <div className="hud-dock-body">{children}</div>}
      {open && (
        <div
          role="separator"
          tabIndex={0}
          className="hud-resize"
          aria-orientation={vertical ? "horizontal" : "vertical"}
          aria-label={k.resize(label)}
          title={k.resize(label)}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={endDrag}
          onPointerCancel={endDrag}
          onDoubleClick={reset}
          onKeyDown={onKeyDown}
        />
      )}
    </section>
  );
}
