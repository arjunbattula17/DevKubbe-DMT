// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Komut paleti (Ctrl+Shift+P): oturuma geç, yeni oturum aç, bölünmüş görünüm gibi eylemler tek arama kutusundan.
 * Ok tuşları + Enter + Esc; yazdıkça süzülür. Görünüm yalnız seçenek listesidir, kendi başına bir şey çalıştırmaz. */
import { CornerDownLeft, Search } from "lucide-react";
import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { tr } from "@/i18n/tr";
import { LOCALE } from "@/i18n/lang";

const t = tr.terminal.palette;

export interface PaletteItem {
  id: string;
  group: string;
  label: string;
  hint?: string;
  /** Satırın solundaki simge/rozet. */
  lead?: ReactNode;
  run: () => void;
}

const fold = (s: string) => s.toLocaleLowerCase(LOCALE);

export function Palette({ open, onClose, getItems }: { open: boolean; onClose: () => void; getItems: () => PaletteItem[] }) {
  const [items, setItems] = useState<PaletteItem[]>([]);
  const [query, setQuery] = useState("");
  const [index, setIndex] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLUListElement>(null);

  const shown = useMemo(() => {
    const q = fold(query.trim());
    if (!q) return items;
    return items.filter((i) => fold(`${i.label} ${i.hint ?? ""} ${i.group}`).includes(q));
  }, [items, query]);

  useEffect(() => {
    if (open) {
      setItems(getItems());
      setQuery("");
      setIndex(0);
      requestAnimationFrame(() => input.current?.focus());
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  useEffect(() => {
    listRef.current?.querySelector<HTMLElement>('[data-sel="1"]')?.scrollIntoView?.({ block: "nearest" });
  }, [index, shown]);

  if (!open) return null;
  const pick = (i: PaletteItem | undefined) => {
    if (!i) return;
    onClose();
    i.run();
  };
  const groups: string[] = [];
  for (const i of shown) if (!groups.includes(i.group)) groups.push(i.group);

  return (
    <div className="trm-palette-backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="trm-palette hud-panel" role="dialog" aria-modal="true" aria-label={t.title}>
        <div className="trm-palette-search">
          <Search className="size-4" aria-hidden />
          <input ref={input} className="trm-palette-input" value={query} placeholder={t.placeholder} aria-label={t.placeholder}
            onChange={(e) => { setQuery(e.target.value); setIndex(0); }}
            onKeyDown={(e) => {
              if (e.key === "Escape") { e.preventDefault(); onClose(); }
              else if (e.key === "ArrowDown") { e.preventDefault(); setIndex((v) => Math.min(shown.length - 1, v + 1)); }
              else if (e.key === "ArrowUp") { e.preventDefault(); setIndex((v) => Math.max(0, v - 1)); }
              else if (e.key === "Enter") { e.preventDefault(); pick(shown[index]); }
            }} />
          <kbd className="trm-kbd hud-mono">{t.keys.esc}</kbd>
        </div>
        <ul className="trm-palette-list" ref={listRef} role="listbox">
          {groups.map((g) => (
            <li key={g} role="presentation">
              <div className="trm-palette-group hud-mono">{g}</div>
              <ul>
                {shown.filter((i) => i.group === g).map((i) => {
                  const n = shown.indexOf(i);
                  return (
                    <li key={i.id} role="option" aria-selected={n === index}>
                      <button type="button" className="trm-palette-item" data-sel={n === index ? "1" : "0"}
                        onMouseMove={() => setIndex(n)} onClick={() => pick(i)}>
                        <span className="trm-palette-lead">{i.lead}</span>
                        <span className="trm-palette-label">{i.label}</span>
                        {i.hint && <span className="trm-palette-hint hud-mono">{i.hint}</span>}
                        {n === index && <CornerDownLeft className="size-3.5 trm-palette-enter" aria-hidden />}
                      </button>
                    </li>
                  );
                })}
              </ul>
            </li>
          ))}
          {shown.length === 0 && <li className="trm-palette-none hud-mono">{t.none}</li>}
        </ul>
        <div className="trm-palette-foot hud-mono">
          <span><kbd className="trm-kbd">{t.keys.arrows}</kbd>{t.navigate}</span>
          <span><kbd className="trm-kbd">{t.keys.enter}</kbd>{t.run}</span>
          <span><kbd className="trm-kbd">{t.keys.esc}</kbd>{t.close}</span>
        </div>
      </div>
    </div>
  );
}
