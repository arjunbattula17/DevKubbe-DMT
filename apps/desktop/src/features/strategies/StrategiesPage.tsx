// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { CheckCircle2, FileUp, Target, XCircle } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router";
import { actions, useAction, useStrategies } from "@/api/hooks";
import type { StrategyVersion, ValidationResult } from "@/api/types";
import { Badge, Button, Card, Dialog, EmptyState, ErrorNote, Page, PageHeader, Select, Spinner } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { CodeEditor } from "./CodeEditor";

export function ValidationList({ result }: { result: ValidationResult | null }) {
  if (!result) return null;
  if (result.ok) {
    return (
      <div className="flex items-center gap-2 rounded-lg bg-ok-soft px-3 py-2 text-sm text-ok">
        <CheckCircle2 className="size-4" />
        {`${result.name ?? ""} ${result.version ?? ""} · ${tr.strategies.valid(result.rule_count ?? 0)}`}
      </div>
    );
  }
  return (
    <div className="rounded-lg border border-bad/30 bg-bad-soft px-3 py-2 text-sm text-bad">
      <div className="mb-1 flex items-center gap-2 font-medium">
        <XCircle className="size-4" />
        {tr.strategies.invalid(result.errors.length)}
      </div>
      <ul className="space-y-0.5 font-mono text-xs">
        {result.errors.map((e, i) => (
          <li key={i}>{`${e.path}: ${e.message}`}</li>
        ))}
      </ul>
    </div>
  );
}

function ImportDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const navigate = useNavigate();
  const [text, setText] = useState("");
  const [format, setFormat] = useState<"yaml" | "json">("yaml");
  const [result, setResult] = useState<ValidationResult | null>(null);
  const validate = useAction(() => actions.post<ValidationResult>("/api/strategies/validate", { text, format }));
  const doImport = useAction(() => actions.post<StrategyVersion>("/api/strategies/import", { text, format }), [["strategies"]]);
  const s = tr.strategies;
  return (
    <Dialog
      open={open}
      onClose={onClose}
      wide
      title={s.importTitle}
      footer={
        <>
          <Button onClick={onClose}>{tr.common.cancel}</Button>
          <Button disabled={!text.trim()} busy={validate.isPending} onClick={() => validate.mutate(undefined, { onSuccess: setResult })}>
            {s.validate}
          </Button>
          <Button
            variant="primary"
            disabled={!result?.ok}
            busy={doImport.isPending}
            onClick={() => doImport.mutate(undefined, { onSuccess: (v) => navigate(`/stratejiler/${v.key}?v=${v.version}`) })}
          >
            {s.importNow}
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <p className="text-sm text-muted">{s.importHint}</p>
        <div className="flex items-center gap-3">
          <label className="inline-flex cursor-pointer items-center gap-2 rounded-lg border border-line px-3 py-1.5 text-sm hover:bg-panel-2">
            <FileUp className="size-4" />
            {s.chooseFile}
            <input
              type="file"
              accept=".yaml,.yml,.json"
              className="hidden"
              onChange={async (e) => {
                const f = e.target.files?.[0];
                if (!f) return;
                setText(await f.text());
                setFormat(f.name.toLowerCase().endsWith(".json") ? "json" : "yaml");
                setResult(null);
              }}
            />
          </label>
          <Select className="w-32" value={format} onChange={(e) => { setFormat(e.target.value as "yaml" | "json"); setResult(null); }} aria-label={s.format}>
            <option value="yaml">{"YAML"}</option>
            <option value="json">{"JSON"}</option>
          </Select>
        </div>
        <CodeEditor value={text} format={format} height="40vh" onChange={(v) => { setText(v); setResult(null); }} />
        <ValidationList result={result} />
        <ErrorNote error={validate.error ?? doImport.error} />
      </div>
    </Dialog>
  );
}

export function StrategiesPage() {
  const list = useStrategies();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const s = tr.strategies;
  return (
    <Page>
      <PageHeader
        title={s.title}
        subtitle={s.intro}
        actions={<Button variant="primary" icon={<FileUp className="size-4" />} onClick={() => setOpen(true)}>{s.import}</Button>}
      />
      {list.isLoading ? (
        <Spinner />
      ) : list.error ? (
        <ErrorNote error={list.error} />
      ) : (list.data ?? []).length === 0 ? (
        <Card><EmptyState icon={<Target className="size-8" />} title={s.empty} /></Card>
      ) : (
        <div className="grid gap-3 md:grid-cols-2">
          {(list.data ?? []).map((st) => (
            <button key={st.key} type="button" onClick={() => navigate(`/stratejiler/${st.key}`)}
              className="flex flex-col rounded-xl border border-line bg-panel p-4 text-left shadow-sm transition-colors hover:border-accent">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="font-semibold">{st.name}</div>
                  <div className="font-mono text-xs text-muted">{st.key}</div>
                </div>
                <div className="flex flex-wrap justify-end gap-1">
                  {st.builtin ? <Badge title={s.builtinHint}>{s.builtin}</Badge> : null}
                  {st.active_version ? <Badge tone="ok">{`${s.active} ${st.active_version}`}</Badge> : <Badge>{s.noActive}</Badge>}
                  {st.draft_version && <Badge tone="warn">{`${s.draft} ${st.draft_version}`}</Badge>}
                </div>
              </div>
              {st.description && <p className="mt-2 line-clamp-2 text-sm text-muted">{st.description}</p>}
              <div className="mt-auto flex gap-2 pt-3 text-xs text-muted">
                <span>{s.rules(st.rule_count)}</span>
                <span>{"·"}</span>
                <span>{s.assignmentsCount(st.assignment_count)}</span>
                <span>{"·"}</span>
                <span>{tr.labels.category[st.category] ?? st.category}</span>
              </div>
            </button>
          ))}
        </div>
      )}
      <ImportDialog open={open} onClose={() => setOpen(false)} />
    </Page>
  );
}
