// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Proje Genel Bakış'ta SEO çalışmaları (Faz 56): bu projede hangi çalışma yapıldı, hangisi eksik. */
import { Link } from "react-router";
import { useProjectSeoWorks } from "@/api/hooks";
import { Card, ErrorNote, Spinner } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { gunYil } from "@/lib/format";
import { StatusBadge } from "./shared";

const t = tr.seoWork.projectCard;

export function ProjectSeoWorksCard({ projectId, className }: { projectId: number; className?: string }) {
  const works = useProjectSeoWorks(projectId);
  const rows = works.data ?? [];
  const applicable = rows.filter((w) => w.status !== "gerekmez");
  const done = applicable.filter((w) => w.status === "yapildi").length;
  return (
    <Card
      className={className}
      title={t.title}
      actions={<Link to="/seo-calismalari" className="text-xs text-accent hover:underline">{t.open}</Link>}
    >
      {works.error ? (
        <ErrorNote error={works.error} />
      ) : !works.data ? (
        <Spinner />
      ) : rows.length === 0 ? (
        <p className="text-sm text-muted">{t.empty}</p>
      ) : (
        <>
          <p className="mb-2 text-xs text-muted">{t.summary(done, applicable.length)}</p>
          <ul className="divide-y divide-line">
            {rows.map((w) => (
              <li key={w.id} className="flex items-center justify-between gap-2 py-1.5 text-sm">
                <Link to={`/seo-calismalari?calisma=${w.id}`} className="min-w-0 truncate hover:text-accent hover:underline" title={w.note ?? w.title}>
                  {w.title}
                </Link>
                <span className="flex shrink-0 items-center gap-2">
                  {w.link_count > 0 && <span className="tabular text-xs text-muted">{t.links(w.link_count)}</span>}
                  {w.work_date && <span className="tabular text-xs text-muted">{gunYil(w.work_date)}</span>}
                  <StatusBadge status={w.status} />
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
    </Card>
  );
}
