// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Faz 70: projelerin makale stratejileri (repo kökündeki MAKALE-STRATEJISI.md). "Makale yazdır" Claude'a bu dosyayı
 * okutur. Liste zorunlu bölüm ve uzunluk denetimini gösterir; düzenleyici dosyayı yazar (masaüstünde proje klasörüne,
 * sunucuda kaydedenin bilgisayarındaki kopyaya). Commit/push kullanıcıdadır. */
import { Check, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useBlogStrategies, useBlogStrategy, useSaveBlogStrategy } from "@/api/hooks";
import type { BlogStrategyRow, BlogStrategyState } from "@/api/types";
import { Badge, Button, Dialog, EmptyState, ErrorNote, Spinner, Table, Td, Textarea, type Tone } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { once, tarih } from "@/lib/format";
import { checkStrategy } from "./strategy";

const st = tr.radar.strategy;

const STATE_TONE: Record<BlogStrategyState, Tone> = { tam: "ok", eksik: "warn", yok: "bad", repo_yok: "neutral" };

export function StrategiesTab() {
  const list = useBlogStrategies();
  const [openId, setOpenId] = useState<number | null>(null);
  const rows = list.data ?? [];
  if (list.isLoading) return <Spinner />;
  return (
    <div className="space-y-3">
      <p className="text-sm text-muted">{st.intro}</p>
      <ErrorNote error={list.error} />
      {rows.length === 0 ? <EmptyState title={st.empty} /> : (
        <Table head={[st.columns.project, st.columns.state, st.columns.sections, st.columns.words, st.columns.updated, ""]}>
          {rows.map((x) => <StrategyRow key={x.project_id} row={x} onOpen={() => setOpenId(x.project_id)} />)}
        </Table>
      )}
      {openId !== null && <StrategyDialog projectId={openId} onClose={() => setOpenId(null)} />}
    </div>
  );
}

function StrategyRow({ row: x, onOpen }: { row: BlogStrategyRow; onOpen: () => void }) {
  const can = useCan();
  const editable = x.can_edit && can.edit;
  return (
    <tr>
      <Td>
        <div className="font-medium">{x.name}</div>
        {x.domain && <div className="text-caption text-muted">{x.domain}</div>}
      </Td>
      <Td>
        <div className="flex flex-wrap items-center gap-1">
          <Badge tone={STATE_TONE[x.state]}>{st.states[x.state]}</Badge>
          {x.pending && <Badge tone="info" title={st.pendingHint(once(x.pending_at ?? ""), x.pending_by)}>{st.pending}</Badge>}
        </div>
      </Td>
      <Td>{x.missing === null ? tr.common.dash : x.missing === 0 ? st.allSections : st.missing(x.missing)}</Td>
      <Td>{x.words === null ? tr.common.dash : st.words(x.words)}</Td>
      <Td>{x.updated ? tarih(x.updated) : tr.common.dash}</Td>
      <Td>
        {x.state !== "repo_yok" && (
          <Button size="sm" variant={editable && x.state !== "tam" ? "primary" : "ghost"} onClick={onOpen}>
            {!editable ? st.view : x.state === "yok" ? st.create : st.edit}
          </Button>
        )}
      </Td>
    </tr>
  );
}

function StrategyDialog({ projectId, onClose }: { projectId: number; onClose: () => void }) {
  const can = useCan();
  const q = useBlogStrategy(projectId);
  const save = useSaveBlogStrategy();
  const d = q.data;
  const [text, setText] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [confirmDiscard, setConfirmDiscard] = useState(false);
  useEffect(() => {
    if (d && text === null) setText(d.content ?? "");
  }, [d, text]);
  const editable = !!d?.can_edit && can.edit;
  const value = text ?? "";
  const live = useMemo(() => (d ? checkStrategy(value, d.sections, d.min_words) : null), [d, value]);
  const dirty = d !== undefined && value !== (d.content ?? "");
  // Kaydedilmemiş düzenleme varken Esc/Vazgeç pencereyi hemen kapatmaz: önce sorulur (uzun metin geri dönüşsüz gidiyordu).
  const requestClose = () => (editable && dirty && !saved ? setConfirmDiscard(true) : onClose());

  return (
    <Dialog open wide onClose={requestClose} title={d ? st.editTitle(d.name) : ""}
      footer={confirmDiscard ? (
        <>
          <span className="mr-auto self-center text-sm text-warn" role="alert">{st.discardConfirm}</span>
          <Button variant="ghost" onClick={() => setConfirmDiscard(false)}>{st.keepEditing}</Button>
          <Button variant="danger" onClick={onClose}>{st.discard}</Button>
        </>
      ) : (
        <>
          <Button variant="ghost" onClick={requestClose}>{editable ? st.cancel : st.close}</Button>
          {editable && (
            <Button variant="primary" disabled={!dirty || !value.trim()} busy={save.isPending}
              onClick={() => save.mutate({ id: projectId, content: value }, {
                onSuccess: (res) => { setSaved(true); setText(res.content ?? value); },
              })}>
              {st.save}
            </Button>
          )}
        </>
      )}>
      {q.isLoading || !d ? (q.error ? <ErrorNote error={q.error} /> : <Spinner />) : (
        <div className="space-y-3 text-sm">
          <p className="text-xs text-muted">{st.fileHint(d.filename)}</p>
          {!editable && <p className="text-xs text-warn">{d.state === "repo_yok" ? st.noRepo : st.noEdit}</p>}
          {d.source === "kopya" && <p className="text-xs text-muted">{st.sourceCopy}</p>}
          {d.pending && <p className="text-xs text-info">{st.pendingHint(once(d.pending_at ?? ""), d.pending_by)}</p>}
          {live && (
            <div className="rounded-lg border border-line p-3">
              <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold">{st.sectionsTitle}</span>
                <Badge tone={live.words >= d.min_words ? "ok" : "warn"}>{st.wordsLine(live.words, d.min_words)}</Badge>
              </div>
              <ul className="grid gap-x-4 gap-y-0.5 text-xs sm:grid-cols-2 lg:grid-cols-3">
                {live.sections.map((s) => (
                  <li key={s.title} className={s.present ? "flex items-center gap-1 text-ok" : "flex items-center gap-1 text-bad"}>
                    {s.present ? <Check className="size-3.5" /> : <X className="size-3.5" />}
                    {s.title}
                  </li>
                ))}
              </ul>
            </div>
          )}
          {editable && !value && (
            <Button size="sm" onClick={() => setText(d.template)}>{st.useTemplate}</Button>
          )}
          <Textarea aria-label={st.editorLabel} className="min-h-[24rem] font-mono text-xs" value={value} readOnly={!editable}
            onChange={(e) => { setSaved(false); setText(e.target.value); }} />
          {saved && <p className="text-xs text-ok" role="status">{st.saved}</p>}
          <ErrorNote error={save.error} />
        </div>
      )}
    </Dialog>
  );
}
