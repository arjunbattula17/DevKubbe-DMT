// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Kural detayı: sürümler, tanım, son öz-test sonuçları, kullanıldığı stratejiler; testleri çalıştır / Laboratuvarda dene. */
import { FlaskConical, PlayCircle, SearchX } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { actions, useAction, useRule, useRuleDrafts } from "@/api/hooks";
import type { RuleTestReport } from "@/api/types";
import { ApiError } from "@/api/client";
import { UnavailableBadge } from "@/components/status";
import { Badge, Button, Card, EmptyState, ErrorNote, Page, PageHeader, Spinner } from "@/components/ui";
import { CodeEditor } from "@/features/strategies/CodeEditor";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { tarihSaat } from "@/lib/format";
import { ReliabilityBadge, TestResultsTable } from "./shared";

export function RuleDetailPage() {
  const key = useParams().key ?? "";
  const navigate = useNavigate();
  const rule = useRule(key);
  const missing = rule.error instanceof ApiError && rule.error.status === 404;
  // Kütüphanede yoksa kuralı içeren taslak stratejiler gösterilir (kural ancak etkinleştirmede kütüphaneye girer).
  const drafts = useRuleDrafts(key, missing);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [fresh, setFresh] = useState<RuleTestReport | null>(null);
  const v = rule.data?.versions.find((x) => x.id === selectedId) ?? rule.data?.versions[0];
  const rerun = useAction(() => actions.post<RuleTestReport>(`/api/rules/${key}/versions/${v?.id}/selftest`), [["rules"]]);

  const r = tr.rules;
  if (!rule.data && !rule.error) return <Spinner />;
  if (!rule.data || !v) {
    const inDrafts = drafts.data ?? [];
    return (
      <Page>
        <PageHeader title={<span className="font-mono">{key}</span>} actions={<Button onClick={() => navigate("/kurallar")}>{r.backToRules}</Button>} />
        {missing ? (
          <Card>
            <EmptyState icon={<SearchX className="size-6" />} title={r.notFound} hint={r.notFoundHint} />
            {inDrafts.length > 0 && (
              <div className="mt-1 text-center text-sm">
                <p className="text-muted">{r.draftsTitle}</p>
                <ul className="mt-1.5 flex flex-wrap justify-center gap-x-4 gap-y-1">
                  {inDrafts.map((d) => (
                    <li key={`${d.key}@${d.version}`}>
                      <Link to={`/stratejiler/${d.key}`} className="font-medium text-accent hover:underline">{`${d.name} ${d.version}`}</Link>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </Card>
        ) : (
          <ErrorNote error={rule.error} />
        )}
      </Page>
    );
  }
  const last = v.last_test;
  const results = fresh && fresh.rule_key === key ? fresh.results : last?.results ?? [];

  return (
    <Page>
      <PageHeader
        title={<span className="flex items-center gap-3"><span className="font-mono">{key}</span>{v.name_tr}</span>}
        subtitle={v.definition.recommendation}
        actions={
          <>
            <Button icon={<FlaskConical className="size-4" />} onClick={() => navigate(`/kurallar?sekme=laboratuvar&kural=${v.id}`)}>{r.tryInLab}</Button>
            <Button variant="primary" icon={<PlayCircle className="size-4" />} busy={rerun.isPending}
              onClick={() => rerun.mutate(undefined, { onSuccess: setFresh })}>{r.runTests}</Button>
          </>
        }
      />
      <ErrorNote error={rerun.error} />

      {rule.data.versions.length > 1 && (
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-sm text-muted">{r.versionsTitle}</span>
          {rule.data.versions.map((x) => (
            <button
              key={x.id}
              onClick={() => { setSelectedId(x.id); setFresh(null); }}
              className={cn("flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-sm", x.id === v.id ? "border-accent bg-accent-soft" : "border-line hover:bg-panel-2")}
            >
              <span className="font-mono">{`#${x.id}`}</span>
              <ReliabilityBadge value={x.reliability} />
            </button>
          ))}
        </div>
      )}

      <Card title={r.lastTest}>
        <div className="mb-3 flex flex-wrap items-center gap-2 text-sm">
          <ReliabilityBadge value={fresh?.verdict ?? v.reliability} />
          <span>{fresh?.reason_tr ?? last?.reason_tr ?? r.neverTested}</span>
          {!v.executable && <UnavailableBadge title={r.notExecutableHint} />}
          {last && !fresh && (
            <span className="text-xs text-muted">{r.lastTestAt(tarihSaat(last.created_at), r.trigger[last.trigger] ?? last.trigger, last.engine_version)}</span>
          )}
          {last && !last.current_engine && !fresh && <Badge tone="warn">{r.oldEngine}</Badge>}
        </div>
        {results.length > 0 && <TestResultsTable results={results} />}
      </Card>

      <div className="grid gap-4 lg:grid-cols-[1fr_20rem]">
        <Card title={r.definition}>
          <CodeEditor value={JSON.stringify(v.definition, null, 2)} format="json" readOnly height="28rem" />
        </Card>
        <Card title={r.usedIn}>
          {v.used_in.length === 0 ? <p className="text-sm text-muted">{r.notUsed}</p> : (
            <ul className="space-y-1.5 text-sm">
              {v.used_in.map((u) => (
                <li key={`${u.key}@${u.version}`} className="flex items-center gap-2">
                  <Link className="text-accent hover:underline" to={`/stratejiler/${u.key}?v=${u.version}`}>{`${u.name} ${u.version}`}</Link>
                  <Badge tone={u.status === "active" ? "ok" : u.status === "draft" ? "warn" : "neutral"}>{tr.strategies.status[u.status]}</Badge>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </Page>
  );
}
