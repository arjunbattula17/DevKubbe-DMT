// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Kullanım amacı seçimi (karşılama ve Ayarlar › Menü düzeni). Çoklu seçilir; "Hepsi" tek başına durur. */
import { tr } from "@/i18n/tr";
import { type Purpose, PURPOSES, togglePurpose } from "@/lib/workspace";

export function PurposePicker({ title, hint, value, onChange }: {
  title: string;
  hint: string;
  value: readonly Purpose[];
  onChange: (next: Purpose[]) => void;
}) {
  return (
    <fieldset>
      <legend className="text-sm font-medium">{title}</legend>
      <p className="mt-0.5 text-xs text-muted">{hint}</p>
      <div className="mt-2 grid gap-2 sm:grid-cols-2">
        {PURPOSES.map((p) => (
          <label key={p} className="flex cursor-pointer items-center gap-2.5 rounded-lg border border-line bg-panel-2 px-3 py-2.5 text-sm has-checked:border-accent">
            <input type="checkbox" checked={value.includes(p)} onChange={() => onChange(togglePurpose(value, p))} />
            {tr.welcome.purposes[p]}
          </label>
        ))}
      </div>
    </fieldset>
  );
}
