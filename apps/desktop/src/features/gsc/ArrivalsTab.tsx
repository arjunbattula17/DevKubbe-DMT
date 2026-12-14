// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Trafik > Veri gelişi (gsc-panel widget'ının "Yeni veri ne zaman geldi?" kutusu): arama motoruna yeni günün
 * verisinin fark edildiği anlar, motor başına görülme saati aralığı ve son kontroller.
 */
import { useTrafficArrivals } from "@/api/hooks";
import type { TrafficArrival, TrafficEngine } from "@/api/types";
import { Card, ErrorNote, Spinner, Table, Td } from "@/components/ui";
import { ayniGun, bulunmaEki, gelisAraligi, gun, saat, tarih, tarihSaat } from "@/lib/format";
import { ENGINES, EngineLabel, t } from "./shared";
import { ArrivalClock } from "./TrafficTabsHud";

const a = t.arrivals;

/** Gerçek geliş, verinin henüz olmadığı son kontrol ile fark edildiği kontrol arasındadır. */
function seenText(x: TrafficArrival): string {
  const seen = saat(x.detected_at);
  if (!x.previous_check_at) return a.seenAt(seen, bulunmaEki(seen));
  const before = ayniGun(x.previous_check_at, x.detected_at) ? saat(x.previous_check_at) : tarihSaat(x.previous_check_at);
  return a.between(before, seen);
}

export function ArrivalsTab({ engine }: { engine: TrafficEngine | null }) {
  const q = useTrafficArrivals(engine);
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorNote error={q.error} />;
  const d = q.data;
  if (!d) return null;
  const engines = engine ? [engine] : ENGINES.filter((e) => d.items.some((x) => x.engine === e));
  const summaries = engines.flatMap((e) => {
    const times = d.items.filter((x) => x.engine === e).map((x) => x.detected_at);
    const range = gelisAraligi(times);
    return range ? [{ engine: e, text: a.summary(t.engines[e], times.length, range) }] : [];
  });
  const checks = (engine ? [engine] : ENGINES).flatMap((e) => {
    const at = d.checked_at[e];
    return at ? [a.lastCheck(t.engines[e], tarihSaat(at))] : [];
  });
  const c = a.columns;
  return (
    <div className="trf-tab space-y-5">
    <ArrivalClock items={d.items} engines={engines} />
    <Card title={engine ? a.titleEngine(t.engines[engine]) : a.title}>
      <div className="space-y-4">
        {summaries.length > 0 && (
          <div className="space-y-1">
            {summaries.map((s) => (
              <p key={s.engine} className="flex items-center gap-2 text-sm">
                <EngineLabel engine={s.engine}>{s.text}</EngineLabel>
              </p>
            ))}
          </div>
        )}
        {d.items.length === 0 ? (
          <p className="text-sm text-muted">{a.empty}</p>
        ) : (
          <div className="trf-grid">
          <Table head={[...(engine ? [] : [c.engine]), c.day, c.seen, c.source]}>
            {d.items.map((x) => (
              <tr key={x.id}>
                {!engine && (
                  <Td>
                    <EngineLabel engine={x.engine} />
                  </Td>
                )}
                <Td className="whitespace-nowrap">{a.dayData(gun(x.date))}</Td>
                <Td>
                  <div className="whitespace-nowrap">{tarih(x.detected_at)}</div>
                  <div className="text-xs text-muted">{seenText(x)}</div>
                </Td>
                <Td className="text-xs text-muted">{a.source[x.source] ?? x.source}</Td>
              </tr>
            ))}
          </Table>
          </div>
        )}
        <p className="text-xs text-muted">{a.note(d.wait_hours)}</p>
        {checks.length > 0 && <p className="text-xs text-muted">{`${a.lastChecks}: ${checks.join(" · ")}`}</p>}
      </div>
    </Card>
    </div>
  );
}
