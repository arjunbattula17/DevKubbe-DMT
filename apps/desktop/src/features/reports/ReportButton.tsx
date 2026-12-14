// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Rapor (Faz 16): proje bazlı CSV/JSON/Excel/PDF dışa aktarma. PDF, Playwright/Chromium bağımlılığı
 * paketleme onayı gerektirdiğinden bu sürümde kapalıdır (bkz. pcc.reports.pdf.REAL_PDF_RENDER_ENABLED);
 * PDF düğmesi nedeniyle birlikte devre dışı görünür. */
import { Download } from "lucide-react";
import { useEngineOff, useGenerateReport } from "@/api/hooks";
import type { ReportFormat } from "@/api/types";
import { Button, ErrorNote } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { downloadBase64 } from "@/lib/download";

const s = tr.reports;

export function ReportButton({ projectId }: { projectId: number }) {
  const generate = useGenerateReport(projectId);
  const pdfOff = useEngineOff("pdf");
  const run = (format: ReportFormat) =>
    generate.mutate(format, {
      onSuccess: (res) => downloadBase64(res.filename, res.content_type, res.data_base64),
    });
  return (
    <div className="flex flex-col items-end gap-1">
      <div className="flex items-center gap-1">
        {(Object.keys(s.formats) as ReportFormat[]).map((fmt) => (
          <Button key={fmt} size="sm" variant="ghost" busy={generate.isPending} icon={<Download className="size-3.5" />}
                  disabled={fmt === "pdf" && pdfOff} onClick={() => run(fmt)}
                  title={fmt === "pdf" && pdfOff ? s.pdfDisabledHint : s.hint}>
            {s.formats[fmt]}
          </Button>
        ))}
      </div>
      <ErrorNote error={generate.error} />
    </div>
  );
}
