// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Seçili sekmeyi adres satırında (`?sekme=`) tutar: yenilemede ve bağlantıyla doğrudan açılışta korunur. */
import { useSearchParams } from "react-router";

export function useTabParam<K extends string>(keys: readonly K[], fallback: K, param = "sekme"): [K, (key: K) => void] {
  const [params, setParams] = useSearchParams();
  const raw = params.get(param);
  const value = raw !== null && (keys as readonly string[]).includes(raw) ? (raw as K) : fallback;
  const set = (key: K) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (key === fallback) next.delete(param);
        else next.set(param, key);
        return next;
      },
      { replace: true },
    );
  return [value, set];
}
