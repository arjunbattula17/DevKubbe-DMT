// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Kontrol Kuyruğu: elle sayfa ekleme ve proje başına otomatik ekleme kipi pencereleri. */
import { useState } from "react";
import { useProjects } from "@/api/hooks";
import { Button, Dialog, ErrorNote, Field, Input, Select, Spinner, Textarea } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { useReviewAdd, useReviewSetMode, useReviewSettings } from "./api";

const q = tr.queue;

export function AddPageDialog({ open, onClose, defaultProjectId, onAdded }: {
  open: boolean;
  onClose: () => void;
  defaultProjectId: number | null;
  onAdded: (id: number, created: boolean) => void;
}) {
  const projects = useProjects();
  const add = useReviewAdd();
  const [projectId, setProjectId] = useState<number | null>(defaultProjectId);
  const [url, setUrl] = useState("");
  const [note, setNote] = useState("");
  const close = () => {
    add.reset();
    setUrl("");
    setNote("");
    onClose();
  };
  const submit = () => {
    if (!projectId || !url.trim()) return;
    add.mutate(
      { project_id: projectId, url: url.trim(), note: note.trim() || undefined },
      { onSuccess: (res) => { onAdded(res.item.id, res.created); close(); } },
    );
  };
  return (
    <Dialog
      open={open}
      onClose={close}
      title={q.addDialog.title}
      footer={
        <>
          <Button onClick={close}>{q.addDialog.cancel}</Button>
          <Button variant="primary" busy={add.isPending} disabled={!projectId || !url.trim()} onClick={submit}>{q.addDialog.submit}</Button>
        </>
      }
    >
      <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); submit(); }}>
        <Field label={q.addDialog.project}>
          <Select value={projectId ?? ""} onChange={(e) => setProjectId(e.target.value ? Number(e.target.value) : null)}>
            <option value="">{q.addDialog.chooseProject}</option>
            {(projects.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
        </Field>
        <Field label={q.addDialog.url} hint={q.addDialog.urlHint}>
          <Input value={url} maxLength={2000} placeholder="https://" onChange={(e) => setUrl(e.target.value)} />
        </Field>
        <Field label={q.addDialog.note}>
          <Textarea value={note} maxLength={4000} placeholder={q.addDialog.notePlaceholder} onChange={(e) => setNote(e.target.value)} />
        </Field>
        <ErrorNote error={add.error} />
      </form>
    </Dialog>
  );
}

export function AutoSettingsDialog({ open, onClose, canEdit }: { open: boolean; onClose: () => void; canEdit: boolean }) {
  const settings = useReviewSettings(open);
  const setMode = useReviewSetMode();
  const s = q.settings;
  return (
    <Dialog open={open} onClose={onClose} wide title={s.title} footer={<Button onClick={onClose}>{s.close}</Button>}>
      <div className="space-y-3">
        <p className="text-sm text-muted">{s.hint}</p>
        <ul className="space-y-1 text-xs text-muted">
          {Object.keys(s.modes).map((k) => <li key={k}><span className="font-medium text-ink">{s.modes[k]}</span>{` — ${s.modeHint[k]}`}</li>)}
        </ul>
        <ErrorNote error={setMode.error} />
        {settings.isLoading ? <Spinner /> : settings.error ? <ErrorNote error={settings.error} /> : (
          <div className="divide-y divide-line rounded-lg border border-line">
            {(settings.data?.projects ?? []).map((p) => (
              <div key={p.project_id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
                <span className="text-sm font-medium">{p.project_name}</span>
                <Select className="w-80" value={p.auto_mode} disabled={!canEdit || setMode.isPending} aria-label={s.mode}
                  onChange={(e) => setMode.mutate({ projectId: p.project_id, mode: e.target.value })}>
                  {Object.keys(s.modes).map((k) => <option key={k} value={k}>{s.modes[k]}</option>)}
                </Select>
              </div>
            ))}
          </div>
        )}
      </div>
    </Dialog>
  );
}
