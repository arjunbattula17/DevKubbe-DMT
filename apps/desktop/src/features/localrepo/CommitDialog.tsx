// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Commit ayrıntısı: tıklanınca tam açıklama, yazan, tarih, değişen dosyalar ve GitHub bağlantısı.
 * Bilgi projenin bilgisayardaki git deposundan okunur; depo yoksa Coolify'daki mesaj gösterilir. */
import { ExternalLink } from "lucide-react";
import { useState } from "react";
import { useCommitDetail } from "@/api/hooks";
import { Button, Dialog, ErrorNote, Spinner } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { once, tarihSaat } from "@/lib/format";

const c = tr.release.commit;

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="grid grid-cols-[110px_1fr] gap-2 text-sm">
      <span className="text-muted">{label}</span>
      <span className="min-w-0 break-words">{children}</span>
    </div>
  );
}

function CommitBody({ projectId, sha, fallback }: { projectId: number | null; sha: string; fallback: string | null }) {
  const q = useCommitDetail(projectId, sha);
  if (projectId === null) {
    return (
      <div className="space-y-3">
        <p className="text-sm text-muted">{c.noProject}</p>
        <Row label={c.sha}><span className="font-mono">{sha}</span></Row>
        {fallback && <Row label={c.coolifyMessage}><span className="whitespace-pre-wrap">{fallback}</span></Row>}
      </div>
    );
  }
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorNote error={q.error} />;
  const d = q.data;
  if (!d) return null;
  const github = d.github_url && (
    <a className="inline-flex items-center gap-1 text-sm text-accent hover:underline" href={d.github_url} target="_blank" rel="noreferrer">
      <ExternalLink className="size-3.5" />
      {c.github}
    </a>
  );
  if (!d.found) {
    return (
      <div className="space-y-3">
        <p className="text-sm text-warn">{d.reason}</p>
        <Row label={c.sha}><span className="font-mono">{sha}</span></Row>
        {fallback && <Row label={c.coolifyMessage}><span className="whitespace-pre-wrap">{fallback}</span></Row>}
        {github}
      </div>
    );
  }
  const files = d.files ?? [];
  const sameCommitter = d.committer === d.author;
  return (
    <div className="space-y-3">
      <pre className="max-h-64 overflow-auto whitespace-pre-wrap rounded-lg bg-panel-2 p-3 font-sans text-sm text-ink">{d.message}</pre>
      <Row label={c.author}>{d.author}{d.author_email && <span className="text-muted">{` <${d.author_email}>`}</span>}</Row>
      {!sameCommitter && <Row label={c.committer}>{d.committer}</Row>}
      <Row label={c.date}>{tarihSaat(d.authored_at)}<span className="text-muted">{tr.coolify.when(once(d.authored_at))}</span></Row>
      <Row label={c.sha}><span className="font-mono text-xs">{d.sha}</span></Row>
      {github}
      {files.length > 0 && (
        <details open={files.length <= 15}>
          <summary className="cursor-pointer text-sm font-medium">{c.files(files.length)}</summary>
          <ul className="mt-2 max-h-64 space-y-0.5 overflow-auto font-mono text-xs">
            {files.map((f) => (
              <li key={f.path} className="flex gap-3">
                <span className="w-20 shrink-0 text-right">
                  <span className="text-ok">{f.added === null ? "" : `+${f.added}`}</span>
                  {f.added !== null && " "}
                  <span className="text-bad">{f.deleted === null ? c.lines(null, null) : `−${f.deleted}`}</span>
                </span>
                <span className="min-w-0 break-all text-muted">{f.path}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

/** Kısa commit satırı; tıklanınca ayrıntı penceresi açılır. */
export function CommitButton({ projectId, sha, message, className }: {
  projectId: number | null; sha: string; message: string | null; className?: string;
}) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" title={c.open} onClick={(e) => { e.stopPropagation(); setOpen(true); }}
        className={cn("min-w-0 truncate text-left font-mono hover:text-accent hover:underline", className)}>
        {tr.coolify.commitLine(sha, message)}
      </button>
      {open && (
        <Dialog open onClose={() => setOpen(false)} title={c.title(sha)} wide
          footer={<Button variant="ghost" onClick={() => setOpen(false)}>{tr.common.close}</Button>}>
          <CommitBody projectId={projectId} sha={sha} fallback={message} />
        </Dialog>
      )}
    </>
  );
}
