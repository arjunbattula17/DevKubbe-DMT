// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Sağ tık menüsü (Faz 85). Tarayıcı menüsü yerine uygulamanın kendi menüsü: imlecin yanında açılır, pencereden
 * taşmaz, dışarı tıklama / Esc / kaydırma / pencere değişimi kapatır. Klavye: açılınca ilk öğe odaklanır, ↑↓ gezinir,
 * Enter/Boşluk çalıştırır (role="menu" + menuitem). Menü document.body'ye çizilir (portal).
 */
import type { LucideIcon } from "lucide-react";
import { type MouseEvent as ReactMouseEvent, type ReactNode, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import "./command.css";

export interface MenuAction {
  id: string;
  label: string;
  icon?: LucideIcon;
  meta?: string;
  /** Seçilemez (neden etikette yazar). */
  disabled?: boolean;
  run: () => void;
}

interface MenuState {
  x: number;
  y: number;
  title: string;
  actions: MenuAction[];
  /** Menüyü açan öğe: yalnız onu içeren alan kayarsa menü kapanır. */
  anchor: Element | null;
}

export function useContextMenu(): {
  openAt: (e: ReactMouseEvent, title: string, actions: MenuAction[]) => void;
  menu: ReactNode;
} {
  const [state, setState] = useState<MenuState | null>(null);
  const close = useCallback(() => setState(null), []);
  const openAt = useCallback((e: ReactMouseEvent, title: string, actions: MenuAction[]) => {
    e.preventDefault();
    e.stopPropagation();
    setState({ x: e.clientX, y: e.clientY, title, actions, anchor: e.currentTarget instanceof Element ? e.currentTarget : null });
  }, []);
  // Gövdeye taşınır: menü, kesik köşeli (clip-path) ve bulanık zeminli (backdrop-filter) panellerin içinde açılınca
  // o panelle kırpılır ve konumu panele göre kayar (sabit konumlu öğenin kapsayıcısı olurlar).
  return { openAt, menu: state ? createPortal(<ContextMenu {...state} onClose={close} />, document.body) : null };
}

function ContextMenu({ x, y, title, actions, anchor, onClose }: MenuState & { onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState({ left: x, top: y });

  // Pencereden taşmasın: ölçülüp sağ/alt kenarda içeri alınır.
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const r = el.getBoundingClientRect();
    const left = Math.max(6, Math.min(x, window.innerWidth - r.width - 6));
    const top = Math.max(6, Math.min(y, window.innerHeight - r.height - 6));
    if (left !== pos.left || top !== pos.top) setPos({ left, top });
  }, [x, y, pos.left, pos.top]);

  useEffect(() => {
    const prev = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    ref.current?.querySelector<HTMLElement>("[role='menuitem']:not(:disabled)")?.focus();
    const down = (e: PointerEvent) => {
      if (!ref.current?.contains(e.target as Node)) onClose();
    };
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
      }
    };
    // Yalnız gerçek pencere değişimi kapatır: sayfa açılışı sonunda yapay "resize" gönderiliyor (Layout finish()).
    const resize = (e: Event) => {
      if (e.isTrusted) onClose();
    };
    // Yalnız menüyü açan öğeyi içeren alan kayarsa (menü yerinden kopar); başka yerdeki kayma (terminal çıktısı) kapatmaz.
    const scroll = (e: Event) => {
      const t = e.target;
      if (t === document || (t instanceof Node && anchor && t.contains(anchor))) onClose();
    };
    document.addEventListener("pointerdown", down, true);
    document.addEventListener("keydown", key, true);
    window.addEventListener("scroll", scroll, true);
    window.addEventListener("resize", resize);
    window.addEventListener("blur", onClose);
    return () => {
      document.removeEventListener("pointerdown", down, true);
      document.removeEventListener("keydown", key, true);
      window.removeEventListener("scroll", scroll, true);
      window.removeEventListener("resize", resize);
      window.removeEventListener("blur", onClose);
      if (prev?.isConnected) prev.focus({ preventScroll: true });
    };
  }, [onClose, anchor]);

  const items = () => [...(ref.current?.querySelectorAll<HTMLElement>("[role='menuitem']:not(:disabled)") ?? [])];
  const move = (dir: 1 | -1) => {
    const list = items();
    const i = list.indexOf(document.activeElement as HTMLElement);
    list[(i + dir + list.length) % list.length]?.focus();
  };

  return (
    <div
      ref={ref}
      role="menu"
      aria-label={title}
      className="ctx-menu"
      style={{ left: pos.left, top: pos.top }}
      onContextMenu={(e) => e.preventDefault()}
      onKeyDown={(e) => {
        if (e.key === "ArrowDown") {
          e.preventDefault();
          move(1);
        } else if (e.key === "ArrowUp") {
          e.preventDefault();
          move(-1);
        } else if (e.key === "Home" || e.key === "End") {
          e.preventDefault();
          const list = items();
          list[e.key === "Home" ? 0 : list.length - 1]?.focus();
        } else if (e.key === "Tab") {
          // Menü kalıcı bir odak alanı değil: Tab menüyü kapatır, odak açan öğeye döner (APG menü davranışı).
          e.preventDefault();
          onClose();
        }
      }}
    >
      <div className="ctx-title" aria-hidden>{title}</div>
      {actions.map((a) => (
        <button
          key={a.id}
          type="button"
          role="menuitem"
          tabIndex={-1}
          disabled={a.disabled}
          className="ctx-item"
          onClick={() => {
            onClose();
            a.run();
          }}
        >
          {a.icon && <a.icon className="size-3.5" aria-hidden />}
          <span>{a.label}</span>
          {a.meta && <span className="ctx-meta">{a.meta}</span>}
        </button>
      ))}
    </div>
  );
}
