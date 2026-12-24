// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Metindeki terim: üzerine gelince, klavyeyle odaklanınca ya da dokununca tek cümlelik açıklaması açılır; Esc kapatır. */
import { Fragment, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { splitTerms, type TermKey, termText } from "./terms";
import "./intro.css";

const GAP = 6;

export function Term({ id, word }: { id: TermKey; word: string }) {
  const [open, setOpen] = useState(false);
  const tipId = useId();
  const button = useRef<HTMLButtonElement>(null);
  const tip = useRef<HTMLSpanElement>(null);

  // `popover` balonu en üst katmana alır: kesik köşeli panel (clip-path) ve kaydırma alanı onu kırpmaz.
  useLayoutEffect(() => {
    const t = tip.current;
    const b = button.current?.getBoundingClientRect();
    if (!open || !t || !b) return;
    t.showPopover?.();
    const below = b.bottom + GAP;
    const fits = below + t.offsetHeight <= window.innerHeight - GAP;
    t.style.top = `${Math.max(GAP, fits ? below : b.top - GAP - t.offsetHeight)}px`;
    t.style.left = `${Math.max(GAP, Math.min(b.left, window.innerWidth - t.offsetWidth - GAP))}px`;
    return () => {
      if (t.isConnected) t.hidePopover?.();
    };
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const close = () => setOpen(false);
    const key = (e: KeyboardEvent) => e.key === "Escape" && close();
    window.addEventListener("scroll", close, true);
    window.addEventListener("resize", close);
    window.addEventListener("keydown", key);
    return () => {
      window.removeEventListener("scroll", close, true);
      window.removeEventListener("resize", close);
      window.removeEventListener("keydown", key);
    };
  }, [open]);

  return (
    <span className="term" onPointerEnter={(e) => e.pointerType === "mouse" && setOpen(true)}
      onPointerLeave={(e) => e.pointerType === "mouse" && setOpen(false)}>
      <button ref={button} type="button" className="term-word" aria-describedby={tipId}
        onFocus={() => setOpen(true)} onBlur={() => setOpen(false)} onClick={() => setOpen(true)}>
        {word}
      </button>
      <span ref={tip} id={tipId} role="tooltip" popover="manual" hidden={!open} className="term-tip">{termText(id)}</span>
    </span>
  );
}

/** Metin; içindeki terimlerin ilk geçişi açıklamalıdır (en çok üçü: satır düğmeye boğulmaz). */
export function TermText({ text, max = 3 }: { text: string; max?: number }) {
  return splitTerms(text, max).map((p, i) => <Fragment key={i}>{typeof p === "string" ? p : <Term id={p.key} word={p.word} />}</Fragment>);
}
