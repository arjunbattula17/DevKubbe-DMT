// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Tanıtımdaki örnek görünüm: sayfanın biçimini gösteren durağan çizim. Gerçek veriye bağlı değildir, animasyonu yoktur. */
import { Fragment } from "react";
import { ChevronRight, Image } from "lucide-react";
import type { Sample } from "./requirements";

type Rows = readonly (readonly [string, string])[];

function List({ rows }: { rows: Rows }) {
  return (
    <ul className="pgi-rows">
      {rows.map(([name, value]) => <li key={name}><span>{name}</span><b>{value}</b></li>)}
    </ul>
  );
}

function Chart({ rows }: { rows: Rows }) {
  return (
    <>
      <svg viewBox="0 0 320 110" className="pgi-chart">
        {[25, 55, 85].map((y) => <line key={y} x1="0" x2="320" y1={y} y2={y} />)}
        <path className="pgi-area" d="M0 88 L40 80 L80 84 L120 62 L160 66 L200 44 L240 48 L280 26 L320 18 V110 H0Z" />
        <path className="pgi-line" d="M0 88 L40 80 L80 84 L120 62 L160 66 L200 44 L240 48 L280 26 L320 18" />
      </svg>
      <List rows={rows} />
    </>
  );
}

function Map({ rows }: { rows: Rows }) {
  const pins = [[60, 34], [118, 62], [222, 30], [268, 70]] as const;
  return (
    <>
      <svg viewBox="0 0 320 100" className="pgi-chart">
        {Array.from({ length: 96 }, (_, i) => <circle key={i} className="pgi-dot" cx={10 + (i % 24) * 13} cy={10 + Math.floor(i / 24) * 26} r="1.6" />)}
        {pins.map(([x, y]) => <path key={x} className="pgi-line" d={`M164 50 Q${(164 + x) / 2} ${Math.min(y, 50) - 22} ${x} ${y}`} />)}
        {pins.map(([x, y]) => <circle key={x} className="pgi-pin" cx={x} cy={y} r="4" />)}
        <circle className="pgi-hub" cx="164" cy="50" r="6" />
      </svg>
      <List rows={rows} />
    </>
  );
}

const tiles = (className: string, rows: Rows, icon = false) => (
  <div className={className}>
    {rows.map(([name, value]) => <div key={name}>{icon && <Image className="size-6" />}<b>{value}</b><span>{name}</span></div>)}
  </div>
);

export function SampleView({ kind, rows }: { kind: Sample; rows: Rows }) {
  switch (kind) {
    case "chart": return <Chart rows={rows} />;
    case "map": return <Map rows={rows} />;
    case "cards": return tiles("pgi-cards", rows);
    case "thumbs": return tiles("pgi-cards pgi-thumbs", rows, true);
    case "flow": return (
      <div className="pgi-flow">
        {rows.map(([name, value], i) => (
          <Fragment key={name}>
            {i > 0 && <ChevronRight className="size-4" />}
            <div><b>{value}</b><span>{name}</span></div>
          </Fragment>
        ))}
      </div>
    );
    default: return <List rows={rows} />;
  }
}
