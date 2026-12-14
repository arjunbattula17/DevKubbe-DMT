// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Tek sayfanın açık bulguları, kısa liste (Faz 64). Blog Merkezi yazı penceresi ve sayfa ayrıntısı gibi yerlere
 * yerleştirilir; aynı sorunun Genel SEO kopyası gösterilmez (çekirdek gizler). Sayfa hiç kontrol edilmediyse
 * "sorun yok" denmez (kural 6). Satır bulgu ayrıntısını açar. */
import { CircleCheck } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { useFindings, usePageIntelligence } from "@/api/hooks";
import { ErrorNote } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { sayi } from "@/lib/format";
import { FindingDetailDialog } from "./FindingDetailDialog";
import { FindingSeverityBadge } from "./shared";

const p = tr.findings.pageList;

export function PageFindingsList({ pageId, limit = 8, title = true }: { pageId: number; limit?: number; title?: boolean }) {
  const list = useFindings({ pageId, limit: 200 });
  const intel = usePageIntelligence(pageId);
  const [openId, setOpenId] = useState<number | null>(null);
  const rows = list.data ?? [];
  const shown = rows.slice(0, limit);
  const notChecked = intel.data?.not_checked === true;

  let body;
  if (list.isLoading || intel.isLoading) {
    body = <div className="space-y-1.5" aria-busy="true">{[0, 1, 2].map((i) => <div key={i} className="h-7 animate-pulse rounded-md bg-panel-2" />)}</div>;
  } else if (list.error) {
    body = <ErrorNote error={list.error} />;
  } else if (rows.length === 0) {
    body = notChecked || !intel.data
      ? <p className="text-xs text-muted">{p.notChecked}</p>
      : <p className="flex items-center gap-1.5 text-xs text-ok"><CircleCheck className="size-4" />{p.empty}</p>;
  } else {
    body = (
      <>
        <ul className="space-y-0.5">
          {shown.map((fi) => (
            <li key={fi.id}>
              <button type="button" className="flex w-full items-center gap-2 rounded-md px-1.5 py-1 text-left text-xs hover:bg-panel-2" onClick={() => setOpenId(fi.id)}>
                <FindingSeverityBadge severity={fi.severity} />
                <span className="min-w-0 flex-1 truncate" title={fi.message_tr}>{fi.message_tr}</span>
                <span className="shrink-0 font-mono text-muted">{fi.rule_key}</span>
              </button>
            </li>
          ))}
        </ul>
        <div className="mt-1 flex flex-wrap items-center gap-x-3 px-1.5 text-xs">
          {rows.length > shown.length && <span className="text-muted">{p.more(sayi(rows.length - shown.length))}</span>}
          <Link to={`/sayfalar/${pageId}`} className="text-accent hover:underline">{p.openAll}</Link>
        </div>
      </>
    );
  }

  return (
    <div className="space-y-1.5">
      {title && <h4 className="text-xs font-semibold text-muted">{p.title}</h4>}
      {intel.data?.outdated && !notChecked && <p className="text-xs text-warn">{p.outdated}</p>}
      {body}
      <FindingDetailDialog id={openId} onClose={() => setOpenId(null)} />
    </div>
  );
}
