// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Trafik > site ayrıntısı: geri, ad, alan adı, dönem, dış bağlantılar. */
import { ArrowLeft, FolderOpen } from "lucide-react";
import { useNavigate } from "react-router";
import type { TrafficSiteDetail } from "@/api/types";
import { Button } from "@/components/ui";
import { gun } from "@/lib/format";
import { ENGINES, engineUrl, ExternalButton, t } from "../shared";

export function SiteHeader({ d, onBack }: { d: TrafficSiteDetail; onBack: () => void }) {
  const navigate = useNavigate();
  const full = d.empty ? null : d;
  const account = full?.account_no ?? d.google_account;
  const sub = [d.domain, full && t.kind[full.summary.kind]].filter(Boolean).join(" · ");
  return (
    <div className="space-y-3">
      <Button variant="ghost" size="sm" icon={<ArrowLeft className="size-4" />} onClick={onBack}>{t.detail.back}</Button>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-lg font-semibold">{d.name}</h2>
          {sub && <p className="text-sm text-muted">{sub}</p>}
          {full && (
            <p className="text-xs text-muted">
              {t.detail.window(gun(full.window.start), gun(full.window.end), gun(full.window.prev_start), gun(full.window.prev_end))}
            </p>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          {full &&
            ENGINES.flatMap((e) => {
              const id = full.site_ids[e];
              return id ? [<ExternalButton key={e} href={engineUrl(e, id, "performance", account)}>{t.openIn(t.tools[e])}</ExternalButton>] : [];
            })}
          <Button size="sm" variant="ghost" icon={<FolderOpen className="size-3.5" />} onClick={() => navigate(`/projeler/${d.project_id}`)}>
            {t.detail.projectPage}
          </Button>
        </div>
      </div>
    </div>
  );
}
