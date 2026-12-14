// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Yayına alma onayı: açılınca önizleme istenir (dosyaya dokunulmaz), kullanıcı değişecek dosyaları ve yayına
 * alınamayan yazıları gördükten sonra onaylar. */
import { AlertTriangle } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useBlogPublish } from "@/api/hooks";
import { Badge, Button, Dialog, ErrorNote, Spinner } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { gun } from "@/lib/format";

const b = tr.blog;

type StepState = "idle" | "run" | "ok" | "warn" | "bad" | "ready";

/** Adım izi (Faz 66): önizleme → dosyalar → onay; durum yalnız gerçek istek sonucundan (yazı yok, metin aşağıda). */
function Track({ steps }: { steps: StepState[] }) {
  return (
    <ol className="hud-bpub-track" role="img" aria-label={b.hud.publishTrack}>
      {steps.map((st, i) => <li key={i} data-state={st}><i /></li>)}
    </ol>
  );
}

export function PublishDialog({ projectId, slugs, titles, onClose, onDone }: {
  projectId: number;
  slugs: string[];
  titles: Record<string, string>;
  onClose: () => void;
  onDone: (count: number) => void;
}) {
  const preview = useBlogPublish();
  const apply = useBlogPublish();
  const asked = useRef(false);
  // Faz 70: kapak görseli gerekli taslak, kullanıcı açıkça "görselsiz yayınla" demedikçe yayına alınmaz.
  const [noImage, setNoImage] = useState(false);
  const [blockedOnce, setBlockedOnce] = useState(false);

  useEffect(() => {
    if (asked.current) return;
    asked.current = true;
    preview.mutate({ id: projectId, slugs, confirm: false });
  }, [preview, projectId, slugs]);

  const p = preview.data;
  const refused = Object.entries(p?.refused ?? {});
  const n = p?.publishable.length ?? 0;
  const blocked = p?.image_blocked?.length ?? 0;
  useEffect(() => {
    if (blocked > 0) setBlockedOnce(true);
  }, [blocked]);
  const toggleNoImage = (v: boolean) => {
    setNoImage(v);
    preview.mutate({ id: projectId, slugs, confirm: false, allowNoImage: v });
  };

  return (
    <Dialog open wide onClose={onClose} title={b.publishTitle(slugs.length)}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>{tr.common.cancel}</Button>
          <Button variant="primary" disabled={!n || !p || preview.isPending} busy={apply.isPending}
            onClick={() => apply.mutate({ id: projectId, slugs, confirm: true, allowNoImage: noImage }, { onSuccess: (r) => onDone(r.publishable.length) })}>
            {b.publishConfirm(n)}
          </Button>
        </>
      }>
      <div className="hud-bpub space-y-4 text-sm">
        <Track steps={[
          preview.isPending ? "run" : preview.isError ? "bad" : p ? "ok" : "idle",
          !p ? "idle" : refused.length ? "warn" : p.files.length ? "ok" : "idle",
          apply.isPending ? "run" : apply.isError ? "bad" : apply.isSuccess ? "ok" : n > 0 ? "ready" : "idle",
        ]} />
        <p>{b.publishBody}</p>
        {preview.isPending && <Spinner label={b.previewing} />}
        <ErrorNote error={preview.error ?? apply.error} />
        {blocked > 0 && (
          <div className="rounded-lg bg-warn-soft px-3 py-2 text-warn">
            <div className="flex items-center gap-1.5 font-semibold"><AlertTriangle className="size-4" />{b.publishImageBlocked(blocked)}</div>
          </div>
        )}
        {blockedOnce && (
          <label className="flex items-start gap-2 text-xs" title={b.publishNoImageHint}>
            <input type="checkbox" className="mt-0.5" checked={noImage} disabled={preview.isPending || apply.isPending}
              onChange={(e) => toggleNoImage(e.target.checked)} />
            <span>
              <span className="font-semibold">{b.publishNoImage}</span>
              <span className="block text-muted">{b.publishNoImageHint}</span>
            </span>
          </label>
        )}
        {p && (
          <>
            <div className="hud-bpub-ready flex flex-wrap gap-3">
              <Badge tone="ok">{b.publishable(n)}</Badge>
              <span className="text-muted">{b.publishDate(gun(p.date))}</span>
            </div>
            {n > 0 && (
              <ul className="hud-bpub-list max-h-40 list-disc overflow-auto pl-5">
                {p.publishable.map((s) => <li key={s}>{titles[s] ?? s}</li>)}
              </ul>
            )}
            {p.files.length > 0 && (
              <div className="hud-bpub-files">
                <div className="mb-1 font-semibold">{b.publishFiles}</div>
                <ul className="max-h-40 space-y-0.5 overflow-auto font-mono text-xs">
                  {p.files.map((f) => (
                    <li key={f.path} className="flex items-center gap-2">
                      {f.path}
                      {f.dirty && <Badge tone="warn">{b.dirtyFile}</Badge>}
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {refused.length > 0 && (
              <div className="hud-bpub-refused rounded-lg bg-warn-soft px-3 py-2 text-warn">
                <div className="mb-1 flex items-center gap-1.5 font-semibold"><AlertTriangle className="size-4" />{b.refused}</div>
                <ul className="max-h-40 space-y-0.5 overflow-auto text-xs">
                  {refused.map(([s, why]) => <li key={s}>{`${titles[s] ?? s}: ${why}`}</li>)}
                </ul>
              </div>
            )}
          </>
        )}
      </div>
    </Dialog>
  );
}
