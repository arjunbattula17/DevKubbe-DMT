// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * "Güncellendi: X önce · ↻" göstergesi (Faz 64). Ekrandaki verinin ne zaman alındığını gösterir ve elle yenileme
 * düğmesi verir. Zaman yoksa (henüz alınmadı) "—" yazılır; uydurma "az önce" gösterilmez (kural 6).
 */
import { useEffect, useReducer } from "react";
import { type Query, type QueryKey, useIsFetching, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { tr } from "@/i18n/tr";
import { once, tarihSaat } from "@/lib/format";
import { cn } from "@/lib/cn";

const TICK_MS = 30_000;

/** Sayı (react-query `dataUpdatedAt`, ms) ya da ISO zamanı ISO'ya çevirir; 0/boş = bilinmiyor. */
function toIso(at: number | string | null | undefined): string | null {
  if (at === null || at === undefined || at === "" || at === 0) return null;
  if (typeof at === "number") return Number.isFinite(at) && at > 0 ? new Date(at).toISOString() : null;
  return Number.isNaN(new Date(at).getTime()) ? null : at;
}

export function Freshness({ at, onRefresh, refreshing = false, className }: {
  at: number | string | null | undefined;
  onRefresh?: () => void;
  refreshing?: boolean;
  className?: string;
}) {
  // "X dk önce" metni kendiliğinden ilerlesin diye 30 sn'de bir yeniden çizilir.
  const [, tick] = useReducer((n: number) => n + 1, 0);
  useEffect(() => {
    const t = window.setInterval(tick, TICK_MS);
    return () => window.clearInterval(t);
  }, []);
  const iso = toIso(at);
  return (
    <span className={cn("inline-flex items-center gap-1 text-xs text-muted", className)} data-testid="freshness">
      <span title={iso ? tarihSaat(iso) : undefined}>{tr.freshness.updated(once(iso))}</span>
      {onRefresh && (
        <button
          type="button"
          onClick={onRefresh}
          disabled={refreshing}
          title={refreshing ? tr.freshness.refreshing : tr.freshness.refresh}
          aria-label={refreshing ? tr.freshness.refreshing : tr.freshness.refresh}
          className="rounded p-0.5 hover:bg-panel-2 hover:text-ink disabled:opacity-60"
        >
          <RefreshCw className={cn("size-3.5", refreshing && "animate-spin")} />
        </button>
      )}
    </span>
  );
}

/**
 * Ekranda görünen (gözlemcisi olan) sorguların en eski güncellenme zamanını gösterir; düğme eşleşen tüm sorguları
 * yeniden çeker. `queryKeys` önek listesidir ya da `match` ile anahtar süzülür. Önbellekte verisi olmayan sorgu
 * sayılmaz; hiçbirinde veri yoksa "—".
 */
export function QueryFreshness({ queryKeys = [], match, className }: {
  queryKeys?: QueryKey[];
  match?: (key: QueryKey) => boolean;
  className?: string;
}) {
  const qc = useQueryClient();
  const predicate = (q: Query) => (match ? match(q.queryKey) : false) || queryKeys.some((k) => keyMatches(q.queryKey, k));
  // Getirme bitince bu sayı değişir ve bileşen yeniden çizilir: zaman yeni veriyle güncellenir.
  const fetching = useIsFetching({ predicate }) > 0;
  let oldest: number | null = null;
  for (const q of qc.getQueryCache().findAll({ predicate })) {
    const t = q.state.dataUpdatedAt;
    if (t > 0 && q.getObserversCount() > 0 && (oldest === null || t < oldest)) oldest = t;
  }
  const refresh = () => void qc.invalidateQueries({ predicate });
  return <Freshness at={oldest} onRefresh={refresh} refreshing={fetching} className={className} />;
}

function keyMatches(key: QueryKey, prefix: QueryKey): boolean {
  return prefix.every((p, i) => JSON.stringify(key[i]) === JSON.stringify(p));
}
