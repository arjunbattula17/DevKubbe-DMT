// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Kısayol listesi penceresi (? tuşu) ve tablo (Ayarlar › Genel). İşleyici ve veri: lib/shortcuts.ts. */
import { Keyboard, X } from "lucide-react";
import { Fragment, useEffect, useRef, useState } from "react";
import { tr } from "@/i18n/tr";
import { COMMAND_EVENTS } from "@/lib/commandBus";
import { SHORTCUT_GROUPS } from "@/lib/shortcuts";

const s = tr.shortcuts;

function Keys({ keys }: { keys: readonly string[] }) {
  return (
    <span className="cmd-sheet-keys">
      {keys.map((k, i) => (
        <Fragment key={`${k}-${i}`}>
          {k === s.then ? <span>{k}</span> : <kbd className="cmd-kbd">{k}</kbd>}
        </Fragment>
      ))}
    </span>
  );
}

export function ShortcutTable({ groups = SHORTCUT_GROUPS }: { groups?: typeof SHORTCUT_GROUPS }) {
  return (
    <div className="cmd-sheet-grid">
      {groups.map((g) => (
        <section key={g.title} className="cmd-sheet-group" aria-label={g.title}>
          <div className="cmd-group-title">{g.title}</div>
          {g.rows.map((r) => (
            <div key={r.label} className="cmd-sheet-row">
              <span>{r.label}</span>
              <Keys keys={r.keys} />
            </div>
          ))}
        </section>
      ))}
    </div>
  );
}

export function ShortcutsDialog() {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const show = () => setOpen(true);
    window.addEventListener(COMMAND_EVENTS.shortcuts, show);
    return () => window.removeEventListener(COMMAND_EVENTS.shortcuts, show);
  }, []);
  return open ? <ShortcutsSheet onClose={() => setOpen(false)} /> : null;
}

function ShortcutsSheet({ onClose }: { onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const prev = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const d = ref.current;
    if (d && !d.open) d.showModal();
    return () => {
      if (prev?.isConnected) prev.focus({ preventScroll: true });
    };
  }, []);
  return (
    <dialog
      ref={ref}
      className="cmd-dialog"
      aria-labelledby="pcc-shortcuts-title"
      onClose={onClose}
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="cmd-box">
        <header className="cmd-sheet-head">
          <h2 id="pcc-shortcuts-title" className="cmd-sheet-title">
            <Keyboard className="size-4 text-[var(--hud-cyan)]" aria-hidden />
            {s.title}
          </h2>
          <button type="button" className="cmd-close" aria-label={tr.common.close} title={tr.common.close} onClick={onClose}>
            <X className="size-4" />
          </button>
        </header>
        <div className="cmd-sheet">
          <p className="cmd-sheet-intro">{s.intro}</p>
          <ShortcutTable />
        </div>
      </div>
    </dialog>
  );
}
