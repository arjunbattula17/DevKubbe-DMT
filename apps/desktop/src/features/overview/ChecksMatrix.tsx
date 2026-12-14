// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Site Kontrolleri imza öğesi: proje × kontrol "sağlık matrisi". Her hücre bir projenin bir alandaki durumu
 * (`checkMatrix`, özet kartlarıyla aynı eşikler): sorunlu kırmızı ve nabız atar, sorunsuz turkuaz, taranmamış soluk
 * kesik çerçeve (kural 6: ölçülmemiş hücre ne sorunlu ne sorunsuz sayılır, orana girmez). Hücre projenin ilgili
 * sekmesini açar; sütun başlığı sayfanın sekmesini seçer. Proje adı satırda CSS ile çizilir (alttaki tabloyla aynı
 * metin düğümü yinelenmesin); erişilebilir ad hücre bağlantısındadır. Fikir: güvenlik/uyumluluk panolarının
 * kontrol × varlık ızgaraları (pass/fail/kapsam boşluğu); kod bu proje için yazıldı. Stiller `checks-hud.css`. */
import { Link } from "react-router";
import { tr } from "@/i18n/tr";
import { yuzde } from "@/lib/format";
import { CHECK_TABS, type CheckRowsByTab, type CheckTab, checkMatrix } from "./checks";

const m = tr.checks.matrix;
const SEKME: Record<CheckTab, string> = { guvenlik: "security", performans: "performance", geo: "geo", ui: "ui" };

export function ChecksMatrix({ data, tab, onSelect }: { data: CheckRowsByTab; tab: CheckTab; onSelect: (t: CheckTab) => void }) {
  const rows = checkMatrix(data);
  if (rows.length === 0) return null;
  let issue = 0;
  let clean = 0;
  let unscanned = 0;
  for (const r of rows) {
    for (const t of CHECK_TABS) {
      const s = r.cells[t];
      if (s === "issue") issue += 1;
      else if (s === "clean") clean += 1;
      else if (s === "unscanned") unscanned += 1;
    }
  }
  const scanned = issue + clean;
  const measured = scanned + unscanned;
  const col = (t: CheckTab) => {
    if (!data[t]) return { bad: null, ok: null, scanned: null };
    let bad = 0;
    let ok = 0;
    for (const r of rows) {
      if (r.cells[t] === "issue") bad += 1;
      else if (r.cells[t] === "clean") ok += 1;
    }
    return { bad, ok, scanned: bad + ok };
  };
  return (
    <section className="chk-mx hud-panel" aria-label={m.title}>
      <header className="chk-mx-head">
        <span className="chk-mx-title">{m.title}</span>
        <span className="chk-mx-hint">{m.hint}</span>
      </header>
      <div className="chk-mx-body">
        <div className="chk-mx-grid" role="table" aria-label={m.title}>
          <div className="chk-mx-row chk-mx-row-head" role="row">
            <span className="chk-mx-corner" role="columnheader" />
            {CHECK_TABS.map((t, i) => {
              const c = col(t);
              const total = rows.length;
              return (
                <span key={t} role="columnheader" className="chk-mx-colwrap">
                <button
                  type="button"
                  className="chk-mx-col"
                  data-active={t === tab}
                  aria-pressed={t === tab}
                  title={m.colHint(tr.checks.tabs[t])}
                  onClick={() => onSelect(t)}
                  style={{ animationDelay: `${i * 60}ms` }}
                >
                  <span>{m.col(tr.checks.tabs[t], c.bad, c.scanned)}</span>
                  <span className="chk-mx-colbar" aria-hidden>
                    {c.bad !== null && c.ok !== null && (
                      <>
                        <i data-s="issue" style={{ flexGrow: c.bad }} />
                        <i data-s="clean" style={{ flexGrow: c.ok }} />
                        <i data-s="unscanned" style={{ flexGrow: total - c.bad - c.ok }} />
                      </>
                    )}
                  </span>
                </button>
                </span>
              );
            })}
          </div>
          {rows.map((r, ri) => (
            <div key={r.id} className="chk-mx-row" role="row" style={{ animationDelay: `${Math.min(ri, 10) * 35}ms` }}>
              <span className="chk-mx-name" role="rowheader" aria-label={r.name} data-label={r.name} title={r.name} />
              {CHECK_TABS.map((t) => {
                const s = r.cells[t];
                const label = m.cell(r.name, tr.checks.tabs[t], m.state[s]);
                return (
                  <span key={t} role="cell" className="chk-mx-cellwrap" data-active={t === tab}>
                    {s === "loading" ? (
                      <span className="chk-mx-cell" data-s={s} title={label} aria-label={label} />
                    ) : (
                      <Link to={`/projeler/${r.id}?sekme=${SEKME[t]}`} className="chk-mx-cell" data-s={s} title={label} aria-label={label}>
                        <i aria-hidden />
                      </Link>
                    )}
                  </span>
                );
              })}
            </div>
          ))}
        </div>
        <aside className="chk-mx-side">
          <div className="chk-mx-gauge" data-measured={scanned > 0}>
            <svg viewBox="0 0 120 120" aria-hidden>
              <circle className="chk-g-track" cx="60" cy="60" r="48" />
              {scanned > 0 && (
                <>
                  <circle className="chk-g-arc" data-s="clean" cx="60" cy="60" r="48" pathLength={100}
                    strokeDasharray={`${(clean / measured) * 100} 100`} />
                  <circle className="chk-g-arc" data-s="issue" cx="60" cy="60" r="48" pathLength={100}
                    strokeDasharray={`${(issue / measured) * 100} 100`} strokeDashoffset={-(clean / measured) * 100} />
                </>
              )}
              <circle className="chk-g-ring" cx="60" cy="60" r="38" />
            </svg>
            <span className="chk-mx-gauge-text">{scanned > 0 ? m.healthy(yuzde(clean / scanned)) : m.noMeasure}</span>
          </div>
          <ul className="chk-mx-legend">
            {(["issue", "clean", "unscanned"] as const).map((s) => (
              <li key={s} data-s={s}><i aria-hidden />{m.legend[s]}</li>
            ))}
          </ul>
          <p className="chk-mx-tally">{m.tally(issue, clean, unscanned)}</p>
          <p className="chk-mx-tally">{m.coverage(scanned, measured)}</p>
        </aside>
      </div>
    </section>
  );
}
