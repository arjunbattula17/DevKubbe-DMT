// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Trafik > site ayrıntısı > Sorgular: en çok tıklanan sorgular ve sorgu bazlı "değişim nereden geldi". */
import type { TrafficEngineFilter } from "@/api/types";
import type { Period } from "../shared";
import { ChangesCard, TopCard } from "./common";

export function QueriesSection({ projectId, days, engine, period, multi }: {
  projectId: number;
  days: number;
  engine: TrafficEngineFilter;
  period: Period;
  multi: boolean;
}) {
  return (
    <div className="space-y-5">
      <TopCard projectId={projectId} dim="query" days={days} engine={engine} multi={multi} />
      <ChangesCard projectId={projectId} days={days} engine={engine} period={period} multi={multi} fixedDim="query" />
    </div>
  );
}
