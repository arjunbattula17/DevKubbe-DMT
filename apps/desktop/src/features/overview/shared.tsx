// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Tüm projeler özeti sayfalarının ortak parçaları: proje hücresi, sayı hücresi, onaylı toplu tarama. */
import { ArrowUpRight, RefreshCw } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link } from "react-router";
import { useOverviewScanAll } from "@/api/hooks";
import { Button, Dialog, ErrorNote } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { sayi } from "@/lib/format";

const o = tr.overview;

/** Proje adı + alan adı; tıklanınca projenin ilgili sekmesi açılır. */
export function ProjectCell({ id, name, domain, tab }: { id: number; name: string; domain: string | null; tab: string }) {
  return (
    <Link to={`/projeler/${id}?sekme=${tab}`} className="group flex min-w-40 items-start gap-1.5" title={o.open}>
      <span className="min-w-0">
        <span className="block truncate font-medium group-hover:text-accent">{name}</span>
        {domain && <span className="block truncate text-xs text-muted">{domain}</span>}
      </span>
      <ArrowUpRight className="mt-0.5 size-3.5 shrink-0 text-muted opacity-0 group-hover:opacity-100" />
    </Link>
  );
}

/** Sayaç: ölçülmemişse "—"; sıfırdan büyükse sorun rengiyle. */
export function Count({ value, tone = "bad" }: { value: number | null | undefined; tone?: "bad" | "warn" | "plain" }) {
  if (value === null || value === undefined) return <span className="text-muted">{tr.common.dash}</span>;
  return (
    <span className={cn("tabular", value > 0 && tone === "bad" && "font-medium text-bad", value > 0 && tone === "warn" && "font-medium text-warn", value === 0 && "text-muted")}>
      {sayi(value)}
    </span>
  );
}

/** "x/y" biçiminde oran; ölçülmemişse "—". */
export function Ratio({ n, total, text }: { n: number | undefined; total: number | undefined; text: (n: number, total: number) => string }) {
  if (n === undefined || total === undefined) return <span className="text-muted">{tr.common.dash}</span>;
  return <span className={cn("tabular", total > 0 && n === 0 && "text-warn")}>{text(n, total)}</span>;
}

/** Tüm projelerde taramayı başlatır; sitelere istek gittiği için önce onay ister. */
export function ScanAllButton({ area, projects, label, confirmBody }: {
  area: "images" | "geo" | "security" | "uitest";
  projects: number;
  label?: string;
  confirmBody?: (n: number) => string;
}) {
  const [open, setOpen] = useState(false);
  const scan = useOverviewScanAll(area);
  // Toplu tarama (/api/overview/<alan>/scan) yalnız yöneticiye açık; düzenleyici proje başına taramayı kullanır.
  const can = useCan();
  if (!can.admin) return null;
  return (
    <>
      <Button variant="primary" icon={<RefreshCw className="size-4" />} busy={scan.isPending} disabled={projects === 0} onClick={() => setOpen(true)}>
        {label ?? o.scanAll}
      </Button>
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title={o.confirmTitle}
        footer={
          <>
            <Button variant="ghost" onClick={() => setOpen(false)}>{o.cancel}</Button>
            <Button variant="primary" busy={scan.isPending} onClick={() => scan.mutate(undefined, { onSuccess: () => setOpen(false) })}>
              {o.confirm}
            </Button>
          </>
        }
      >
        <p className="text-sm">{(confirmBody ?? o.confirmBody)(projects)}</p>
        <ErrorNote error={scan.error} />
      </Dialog>
      {scan.isSuccess && <span className="text-xs text-ok">{o.queued(scan.data.queued)}</span>}
    </>
  );
}

/** Sayfa altı açıklaması (ölçüm kaynağı ve sınırlar). */
export function Note({ children }: { children: ReactNode }) {
  return <p className="text-xs text-muted">{children}</p>;
}
