// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { Pencil, Plus, Trash2, Wand2 } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { actions, useAction, usePageTypeName, usePageTypes, useProjectStrategies } from "@/api/hooks";
import type { PageType } from "@/api/types";
import { Badge, Button, Card, Dialog, ErrorNote, Field, Input, Table, Td, Textarea } from "@/components/ui";
import { tr } from "@/i18n/tr";

interface Draft {
  key: string;
  name_tr: string;
  patterns: string;
  exclude: string;
  priority: number;
  slots: string;
  isNew: boolean;
}

const toDraft = (t?: PageType): Draft => ({
  key: t?.key ?? "",
  name_tr: t?.name_tr ?? "",
  patterns: (t?.match.patterns ?? []).join("\n"),
  exclude: (t?.match.exclude ?? []).join("\n"),
  priority: t?.priority ?? 100,
  slots: Object.entries(t?.slots ?? {}).map(([k, v]) => `${k}=${v}`).join("\n"),
  isNew: !t,
});

const lines = (s: string) => s.split("\n").map((x) => x.trim()).filter(Boolean);

/** Desenler ve seçiciler kelime ortasından bölünmez; boşsa sade bir çizgi. */
function Chips({ items }: { items: string[] }) {
  if (items.length === 0) return <span className="text-muted">{tr.common.dash}</span>;
  return (
    <div className="flex flex-wrap gap-1">
      {items.map((x) => (
        <code key={x} className="whitespace-nowrap rounded bg-panel-2 px-1.5 py-0.5 font-mono text-xs ring-1 ring-line">{x}</code>
      ))}
    </div>
  );
}

export function PageTypesCard({ projectId }: { projectId: number }) {
  const types = usePageTypes(projectId);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [url, setUrl] = useState("");
  const [result, setResult] = useState<{ key: string | null; name_tr: string | null; path: string } | null>(null);
  const save = useAction((d: Draft) => actions.put(`/api/projects/${projectId}/page-types/${d.key}`, {
    name_tr: d.name_tr, patterns: lines(d.patterns), exclude: lines(d.exclude), priority: Number(d.priority),
    slots: Object.fromEntries(lines(d.slots).map((l) => [l.split("=")[0]?.trim() ?? "", l.split("=").slice(1).join("=").trim()])),
  }), [["pageTypes", String(projectId)], ["pageTypes"]]);
  const remove = useAction((key: string) => actions.del(`/api/projects/${projectId}/page-types/${key}`), [["pageTypes"]]);
  const classify = useAction(() => actions.post<{ key: string | null; name_tr: string | null; path: string }>(`/api/projects/${projectId}/page-types/classify`, { url }));
  const p = tr.pageTypes;

  return (
    <Card title={p.title} actions={<Button size="sm" icon={<Plus className="size-4" />} onClick={() => setDraft(toDraft())}>{p.add}</Button>}>
      <p className="mb-3 text-xs text-muted">{p.intro}</p>
      <Table head={[p.priority, p.key, p.name, p.patterns, p.exclude, p.slots, ""]}>
        {(types.data ?? []).map((t) => (
          <tr key={t.key}>
            <Td className="tabular text-muted">{t.priority}</Td>
            <Td className="font-mono text-xs">{t.key}</Td>
            <Td className="whitespace-nowrap">{t.name_tr}</Td>
            <Td><Chips items={t.match.patterns} /></Td>
            <Td><Chips items={t.match.exclude ?? []} /></Td>
            <Td><Chips items={Object.entries(t.slots).map(([k, v]) => `${k}=${v}`)} /></Td>
            <Td>
              <span className="flex gap-1">
                <Button size="sm" variant="ghost" aria-label={p.edit} onClick={() => setDraft(toDraft(t))}><Pencil className="size-3.5" /></Button>
                {t.key !== "other" && (
                  <Button size="sm" variant="ghost" aria-label={tr.common.remove} onClick={() => remove.mutate(t.key)}><Trash2 className="size-3.5" /></Button>
                )}
              </span>
            </Td>
          </tr>
        ))}
      </Table>
      <div className="mt-4 flex flex-wrap items-end gap-2">
        <Field label={p.testUrl}>
          <Input className="w-96 font-mono text-xs" placeholder={p.testPlaceholder} value={url} onChange={(e) => setUrl(e.target.value)} />
        </Field>
        <Button icon={<Wand2 className="size-4" />} disabled={!url.trim()} busy={classify.isPending} onClick={() => classify.mutate(undefined, { onSuccess: setResult })}>
          {p.testButton}
        </Button>
        {result && (
          <span className="pb-2 text-sm">
            <span className="font-mono text-xs text-muted">{`${result.path} → `}</span>
            {result.key ? <Badge tone="accent">{p.result(result.name_tr ?? "", result.key)}</Badge> : <Badge tone="warn">{p.noMatch}</Badge>}
          </span>
        )}
      </div>
      <div className="mt-2"><ErrorNote error={remove.error ?? classify.error} /></div>

      <Dialog
        open={draft !== null}
        onClose={() => setDraft(null)}
        title={draft?.isNew ? p.add : `${p.edit}: ${draft?.key ?? ""}`}
        wide
        footer={
          <>
            <Button onClick={() => setDraft(null)}>{tr.common.cancel}</Button>
            <Button variant="primary" busy={save.isPending} disabled={!draft?.key || !draft.name_tr || !draft.patterns.trim()}
              onClick={() => draft && save.mutate(draft, { onSuccess: () => setDraft(null) })}>
              {tr.common.save}
            </Button>
          </>
        }
      >
        {draft && (
          <div className="grid gap-3 md:grid-cols-2">
            <Field label={p.key}><Input className="font-mono" disabled={!draft.isNew} value={draft.key} onChange={(e) => setDraft({ ...draft, key: e.target.value })} /></Field>
            <Field label={p.name}><Input value={draft.name_tr} onChange={(e) => setDraft({ ...draft, name_tr: e.target.value })} /></Field>
            <Field label={p.patterns} hint={tr.strategies.urlPatternHint}><Textarea className="font-mono text-xs" value={draft.patterns} onChange={(e) => setDraft({ ...draft, patterns: e.target.value })} /></Field>
            <Field label={p.exclude}><Textarea className="font-mono text-xs" value={draft.exclude} onChange={(e) => setDraft({ ...draft, exclude: e.target.value })} /></Field>
            <Field label={p.priority}><Input type="number" value={draft.priority} onChange={(e) => setDraft({ ...draft, priority: Number(e.target.value) })} /></Field>
            <Field label={p.slots} hint={p.slotsHint}><Textarea className="font-mono text-xs" value={draft.slots} onChange={(e) => setDraft({ ...draft, slots: e.target.value })} /></Field>
            <div className="md:col-span-2"><ErrorNote error={save.error} /></div>
          </div>
        )}
      </Dialog>
    </Card>
  );
}

export function AppliedStrategiesCard({ projectId }: { projectId: number }) {
  const applied = useProjectStrategies(projectId);
  const pageTypeName = usePageTypeName();
  const p = tr.pageTypes;
  return (
    <Card title={p.applied}>
      {(applied.data ?? []).length === 0 ? (
        <p className="text-sm text-muted">{p.appliedEmpty}</p>
      ) : (
        <ul className="space-y-1.5">
          {(applied.data ?? []).map((a) => (
            <li key={a.id} className="flex items-center justify-between gap-2 text-sm">
              <Link to={`/stratejiler/${a.strategy_key}`} className="font-medium hover:underline">{a.strategy_name}</Link>
              <span className="flex items-center gap-1.5">
                {a.page_type_key && <Badge>{pageTypeName(a.page_type_key)}</Badge>}
                {a.resolved_version ? <Badge tone="ok">{a.resolved_version}</Badge> : <Badge tone="warn">{tr.strategies.noActive}</Badge>}
              </span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
