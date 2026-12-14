// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Yatay yığılmış pay çubuğu (gsc-panel `payCubugu`'nun motordan bağımsız genel hâli): ör. cihaz dağılımı. */
export function SegmentBar({ items, label }: { items: { key: string; label: string; value: number; color: string }[]; label: string }) {
  const shown = items.filter((i) => i.value > 0);
  const total = shown.reduce((a, i) => a + i.value, 0);
  const parts = shown.map((i) => `${i.label} ${Math.round((i.value / Math.max(1, total)) * 100)}%`).join(", ");
  return (
    <div className="flex h-2 w-full min-w-20 overflow-hidden rounded-full bg-panel-2 ring-1 ring-line" role="img" aria-label={`${label}: ${parts}`} title={parts}>
      {shown.map((i) => (
        <span key={i.key} style={{ flexGrow: i.value, background: i.color }} />
      ))}
    </div>
  );
}
