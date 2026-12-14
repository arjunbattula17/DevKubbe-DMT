// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Açık/koyu tema × mobil/tablet/masaüstü hücreleri: listedeki küçük matris ve ayrıntıdaki işaretleme tablosu. */
import { Check } from "lucide-react";
import { Badge, Button, Segmented, type Tone } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { tarihSaat } from "@/lib/format";
import { CELL_KEYS, type CellKey, type CellState, DEVICES, type ReviewItem, THEMES, type UiState } from "./api";

const q = tr.queue;
const L = (rec: Record<string, string>, key: string) => rec[key] ?? key;

const CELL_CLASS: Record<CellState, string> = {
  bekliyor: "bg-panel-2 ring-1 ring-inset ring-line",
  tamam: "bg-ok",
  sorun: "bg-bad",
};

const UI_TONE: Record<UiState, Tone> = { ok: "ok", fail: "bad", error: "warn" };

/** Listedeki 2×3 küçük matris: üst satır açık tema, alt satır koyu tema; soldan mobil, tablet, masaüstü. */
export function MiniMatrix({ item }: { item: Pick<ReviewItem, "cells"> }) {
  // Durumlar yalnız renkle verilmesin: ekran okuyucu her bileşimin durumunu okur.
  const states = THEMES.flatMap((t) => DEVICES.map((d) =>
    q.cellTitle(L(q.theme, t), L(q.device, d), L(q.cellState, item.cells[`${t}.${d}` as CellKey]?.state ?? "bekliyor"))));
  return (
    <div className="inline-grid grid-cols-3 gap-0.5" role="img" aria-label={`${q.columns.cells}: ${states.join(", ")}`}>
      {THEMES.flatMap((t) =>
        DEVICES.map((d) => {
          const key = `${t}.${d}` as CellKey;
          const state = item.cells[key]?.state ?? "bekliyor";
          return (
            <span
              key={key}
              title={q.cellTitle(L(q.theme, t), L(q.device, d), L(q.cellState, state))}
              data-cell={key}
              data-state={state}
              className={cn("size-3 rounded-sm", CELL_CLASS[state])}
            />
          );
        }),
      )}
    </div>
  );
}

/** Ayrıntı penceresindeki işaretleme tablosu: her bileşim için kullanıcının işareti ve UI testinin otomatik sonucu. */
export function CellsEditor({ item, canEdit, busy, onMark }: {
  item: ReviewItem;
  canEdit: boolean;
  busy: boolean;
  onMark: (cells: Partial<Record<CellKey, CellState>>) => void;
}) {
  const d = q.detail;
  const auto = item.uitest?.cells ?? {};
  const pending = CELL_KEYS.filter((k) => item.cells[k].state === "bekliyor");
  const options: Record<CellState, string> = { bekliyor: L(q.cellState, "bekliyor"), tamam: L(q.cellState, "tamam"), sorun: L(q.cellState, "sorun") };
  return (
    <div className="space-y-2">
      <div className="overflow-hidden rounded-lg border border-line">
        {THEMES.map((t) => (
          <div key={t} className="divide-y divide-line border-b border-line last:border-b-0">
            <div className="bg-panel-2 px-3 py-1.5 text-xs font-medium text-muted">{q.theme[t]}</div>
            {DEVICES.map((dev) => {
              const key = `${t}.${dev}` as CellKey;
              const cell = item.cells[key];
              const ui = auto[key];
              return (
                <div key={key} className="flex flex-wrap items-center gap-x-3 gap-y-1.5 px-3 py-2" data-row={key}>
                  <span className={cn("size-3 shrink-0 rounded-sm", CELL_CLASS[cell.state])} />
                  <span className="w-24 text-sm font-medium">{q.device[dev]}</span>
                  <span className="min-w-0 flex-1 text-xs text-muted">
                    {cell.state !== "bekliyor" && cell.by
                      ? d.markedBy(cell.source === "claude" ? d.byClaude : cell.by, tarihSaat(cell.at))
                      : null}
                    {cell.note && <span className="block break-words">{cell.note}</span>}
                  </span>
                  <span className="flex items-center gap-1.5 text-xs text-muted" title={d.auto}>
                    {d.auto}
                    {ui ? <Badge tone={UI_TONE[ui]}>{d.uiStatus[ui]}</Badge> : <span>{d.autoNone}</span>}
                  </span>
                  {canEdit ? (
                    <Segmented
                      size="sm"
                      label={q.cellTitle(L(q.theme, t), L(q.device, dev), L(q.cellState, cell.state))}
                      value={cell.state}
                      options={options}
                      onChange={(state) => {
                        if (!busy && state !== cell.state) onMark({ [key]: state });
                      }}
                    />
                  ) : (
                    <Badge tone={cell.state === "tamam" ? "ok" : cell.state === "sorun" ? "bad" : "neutral"}>{q.cellState[cell.state]}</Badge>
                  )}
                </div>
              );
            })}
          </div>
        ))}
      </div>
      {canEdit && pending.length > 0 && (
        <Button
          size="sm"
          icon={<Check className="size-3.5" />}
          busy={busy}
          onClick={() => onMark(Object.fromEntries(pending.map((k) => [k, "tamam"])) as Partial<Record<CellKey, CellState>>)}
        >
          {d.allOk}
        </Button>
      )}
    </div>
  );
}
