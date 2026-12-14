// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Play Console kartı (Faz 48b): Android uygulamasının inceleme/ret ve politika durumu. PCC bunu ortak Chrome
 * profiliyle Play Console'dan yalnız okur. Okunmamış değer "Okunmadı"dır; "sorun yok" yalnız Play Console açıkça
 * öyle dediğinde ve okunma tarihiyle gösterilir (kural 6). */
import { ExternalLink, RefreshCw } from "lucide-react";
import { useState } from "react";
import { useLinkPlayConsole, useReadPlayConsole } from "@/api/hooks";
import type { AppConsoleDetail, AppConsoleEvent } from "@/api/types";
import { Badge, Button, Card, ErrorNote, Field, Input, OffNote, Table, Td } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { tarih, tarihSaat } from "@/lib/format";
import { SEVERITY_TONE, TONE } from "./shared";

const s = tr.apps.console;

function ReviewLines({ c }: { c: AppConsoleDetail }) {
  const groups = (["rejected", "in_review", "ready", "not_sent"] as const).filter((k) => c.review[k].length > 0);
  if (groups.length === 0) return null;
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      {groups.map((k) => (
        <div key={k}>
          <div className={`text-xs font-medium ${k === "rejected" ? "text-bad" : "text-muted"}`}>{s.review[k]}</div>
          <ul className="mt-1 list-disc space-y-0.5 pl-5 text-sm">
            {c.review[k].map((line, i) => <li key={`${k}-${i}`}>{line}</li>)}
          </ul>
        </div>
      ))}
    </div>
  );
}

function Issues({ c }: { c: AppConsoleDetail }) {
  if (!c.policy_read_at) return <p className="text-sm text-muted">{s.policyNotRead}</p>;
  const active = c.issues.filter((i) => i.present && i.severity !== "resolved");
  return (
    <div className="space-y-2">
      {active.length === 0 && <p className="text-sm text-ok">{s.noIssues}</p>}
      {c.issues.length > 0 && (
        <Table head={[s.issueCols.title, s.issueCols.severity, s.issueCols.status, s.issueCols.deadline, s.issueCols.seen]}>
          {c.issues.map((i) => (
            <tr key={i.id} className={i.present ? undefined : "opacity-60"}>
              <Td>
                <div className="font-medium">{i.title}</div>
                {i.detail && <div className="text-xs text-muted">{i.detail}</div>}
                {!i.present && <div className="text-xs text-muted">{s.gone}</div>}
              </Td>
              <Td><Badge tone={SEVERITY_TONE[i.severity]}>{s.severity[i.severity] ?? i.severity}</Badge></Td>
              <Td className="text-sm">{i.status_text ?? tr.common.dash}</Td>
              <Td className="whitespace-nowrap text-sm" title={i.deadline_text ?? undefined}>
                {i.deadline ? tarih(i.deadline) : (i.deadline_text ?? tr.common.dash)}
              </Td>
              <Td className="whitespace-nowrap text-xs text-muted">{tarihSaat(i.first_seen_at)}</Td>
            </tr>
          ))}
        </Table>
      )}
    </div>
  );
}

function eventDetail(e: AppConsoleEvent): string {
  if (e.kind === "status") return [e.from_tr, e.to_tr].filter(Boolean).join(" → ");
  return e.text ?? tr.common.dash;
}

function History({ events }: { events: AppConsoleEvent[] }) {
  if (events.length === 0) return null;
  return (
    <details>
      <summary className="cursor-pointer text-sm text-muted">{s.history}</summary>
      <div className="mt-2">
        <Table head={[s.historyCols.at, s.historyCols.kind, s.historyCols.detail]}>
          {events.slice(0, 30).map((e, i) => (
            <tr key={`${e.at}-${i}`}>
              <Td className="whitespace-nowrap text-xs">{tarihSaat(e.at)}</Td>
              <Td>{s.eventKind[e.kind] ?? e.kind}</Td>
              <Td className="text-sm">{eventDetail(e)}</Td>
            </tr>
          ))}
        </Table>
      </div>
    </details>
  );
}

function LinkForm({ appId, c }: { appId: number; c: AppConsoleDetail }) {
  const link = useLinkPlayConsole();
  const [url, setUrl] = useState("");
  return (
    <div className="space-y-2">
      <Field label={s.link.label} hint={s.link.hint}>
        <div className="flex flex-wrap items-center gap-2">
          <Input className="w-[28rem] max-w-full" value={url} onChange={(e) => setUrl(e.target.value)} />
          <Button busy={link.isPending} disabled={!url.trim()} onClick={() => link.mutate({ id: appId, url: url.trim() }, { onSuccess: () => setUrl("") })}>
            {s.link.save}
          </Button>
          {c.link_source === "manual" && (
            <Button variant="ghost" busy={link.isPending} onClick={() => link.mutate({ id: appId, url: null })}>{s.link.remove}</Button>
          )}
        </div>
      </Field>
      {c.link_source === "manual" && <p className="text-xs text-muted">{s.link.manual}</p>}
      {link.isSuccess && link.data.linked && <p className="text-sm text-ok">{s.link.saved}</p>}
      <ErrorNote error={link.error} />
    </div>
  );
}

export function ConsoleCard({ appId, c }: { appId: number; c: AppConsoleDetail }) {
  const can = useCan();
  const read = useReadPlayConsole();
  return (
    <Card
      title={s.title}
      actions={
        <div className="flex items-center gap-2">
          {c.console_url && (
            <a href={c.console_url} target="_blank" rel="noreferrer"
               className="inline-flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-sm text-muted hover:bg-panel-2 hover:text-ink">
              <ExternalLink className="size-4" />
              {s.openConsole}
            </a>
          )}
          {can.admin && (
            <Button icon={<RefreshCw className="size-4" />} busy={read.isPending} onClick={() => read.mutate(appId)}>{s.readNow}</Button>
          )}
        </div>
      }
    >
      <div className="space-y-4">
        <p className="text-xs text-muted">{s.intro}</p>
        {read.isSuccess && <p className="text-sm text-ok">{s.queued}</p>}
        <ErrorNote error={read.error} />
        {c.last_error && <OffNote>{c.last_error}</OffNote>}
        <div className="flex flex-wrap items-start gap-x-10 gap-y-3">
          <div className="space-y-1.5">
            <div className="text-ui text-muted">{s.status}</div>
            {c.status_code ? (
              <Badge tone={TONE[c.tone]}>{c.status_tr}</Badge>
            ) : (
              <Badge tone="neutral">{s.notRead}</Badge>
            )}
            {c.status_text && <div className="text-xs text-muted">{s.consoleText(c.status_text)}</div>}
            {c.status_read_at && <div className="text-xs text-muted">{s.readAt(tarihSaat(c.status_read_at))}</div>}
          </div>
          <div className="space-y-1.5">
            <div className="text-ui text-muted">{s.policy}</div>
            {c.policy_read_at ? (
              <Badge tone={c.active_issues ? (c.worst ? SEVERITY_TONE[c.worst] : "warn") : "ok"}>
                {s.activeIssues(c.active_issues ?? 0)}
              </Badge>
            ) : (
              <Badge tone="neutral">{s.notRead}</Badge>
            )}
            {c.policy_read_at && <div className="text-xs text-muted">{s.readAt(tarihSaat(c.policy_read_at))}</div>}
          </div>
          {c.last_attempt_at && (
            <div className="space-y-1.5 text-xs text-muted">{s.lastAttempt(tarihSaat(c.last_attempt_at))}</div>
          )}
        </div>
        <ReviewLines c={c} />
        <Issues c={c} />
        <History events={c.events} />
        {can.admin && (!c.linked || c.link_source === "manual") && <LinkForm appId={appId} c={c} />}
      </div>
    </Card>
  );
}
