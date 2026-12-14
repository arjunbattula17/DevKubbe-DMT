// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Kuyruğa alınan işin ilerlemesi: çalışırken çubuk ve adım metni, bitince ilgili sorgular yenilenir, hata
 * olursa işin Türkçe hata metni gösterilir. Sayfadan çıkılsa da iş sürer (yalnız izleme biter). */
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { useJob } from "@/api/hooks";
import { tr } from "@/i18n/tr";
import { ErrorNote, Progress } from "./ui";

const LIVE = ["queued", "running", "retrying"];

export function JobWatch({ jobId, refresh, queuedText }: {
  jobId: number | null;
  /** İş bitince yenilenecek sorgu anahtarı önekleri. */
  refresh: readonly (readonly unknown[])[];
  queuedText: string;
}) {
  const job = useJob(jobId);
  const qc = useQueryClient();
  const status = job.data?.status;
  const seen = useRef<string | undefined>(undefined);
  useEffect(() => {
    const prev = seen.current;
    seen.current = status;
    if (status && !LIVE.includes(status) && prev !== status) {
      for (const key of refresh) void qc.invalidateQueries({ queryKey: key });
    }
  }, [status, refresh, qc]);
  if (jobId === null || !job.data) return null;
  if (LIVE.includes(job.data.status)) {
    return (
      <div className="space-y-1.5" role="status">
        <p className="text-xs text-muted">{job.data.status === "queued" ? (job.data.progress_text ?? queuedText) : (job.data.progress_text ?? tr.jobWatch.running)}</p>
        {job.data.status === "running" && job.data.agent_user && job.data.agent_name && (
          <p className="text-caption text-info">{tr.jobs.onComputer(job.data.agent_user, job.data.agent_name)}</p>
        )}
        <Progress value={job.data.status === "queued" ? null : job.data.progress} />
      </div>
    );
  }
  if (job.data.status === "failed") return <ErrorNote error={new Error(tr.jobWatch.failed(job.data.error ?? tr.errors.generic))} />;
  if (job.data.status === "completed") return <p className="text-xs text-ok" role="status">{tr.jobWatch.done}</p>;
  return null;
}
