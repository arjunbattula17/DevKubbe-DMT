// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Değişiklikler: tüm projelerde yeni / değişen / kaldırılan / yönlenen sayfalar; tarama koşuları altta, katlanır. */
import { Info } from "lucide-react";
import { QueryFreshness } from "@/components/Freshness";
import { Page, PageHeader } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { ChangesList, RunsCard } from "./ChangesList";

const c = tr.crawl.changes;

export function ChangesPage() {
  return (
    <Page>
      <PageHeader
        title={c.title}
        subtitle={
          <span className="inline-flex items-center gap-1.5">
            {c.subtitle}
            <span title={c.subtitleHint} aria-label={c.subtitleHint} className="cursor-help text-muted">
              <Info className="size-3.5" />
            </span>
          </span>
        }
        actions={<QueryFreshness queryKeys={[["crawl", "changes"], ["crawl", "runs"]]} />}
      />
      <ChangesList />
      <RunsCard />
    </Page>
  );
}
