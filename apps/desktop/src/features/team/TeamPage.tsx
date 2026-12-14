// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Ekip Akışı (Faz 42): ekip üyeleri ve kişi adıyla etkinlik akışı. Proje Kayıtlar sekmesi de aynı akışı kullanır. */
import { useState } from "react";
import { useTeamActivity, useTeamMembers } from "@/api/hooks";
import { Badge, Card, EmptyState, ErrorNote, OffNote, Page, PageHeader, Select, Spinner, Switch, Table, Td } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { actionKind, actorText } from "@/features/system/auditLabels";
import { tr } from "@/i18n/tr";
import { once, tarihSaat } from "@/lib/format";

const t = tr.team;

/** Kişi süzgeçli etkinlik tablosu; `projectId` verilirse yalnız o proje. */
export function ActivityFeed({ projectId, title, defaultSystem = false }: { projectId?: number; title: string; defaultSystem?: boolean }) {
  const can = useCan();
  const [actor, setActor] = useState("");
  const [system, setSystem] = useState(defaultSystem);
  const [limit, setLimit] = useState(150);
  const members = useTeamMembers(projectId);
  const feed = useTeamActivity({ projectId, actor: actor || undefined, includeSystem: system, limit });
  const c = tr.audit.columns;
  const rows = feed.data?.items ?? [];
  return (
    <Card
      title={title}
      actions={
        <div className="flex flex-wrap items-center gap-3">
          {can.server && (
            <Select className="w-48" aria-label={t.allPeople} value={actor} onChange={(e) => setActor(e.target.value)}>
              <option value="">{t.allPeople}</option>
              {(members.data ?? []).map((m) => <option key={m.id} value={m.username}>{m.display_name || m.username}</option>)}
            </Select>
          )}
          <label className="flex items-center gap-2 text-xs text-muted">
            <Switch checked={system} onChange={setSystem} label={t.includeSystem} />
            {t.includeSystem}
          </label>
        </div>
      }
    >
      {feed.error ? <ErrorNote error={feed.error} /> : !feed.data ? <Spinner /> : (
        <>
          <Table head={[c.ts, c.actor, c.action, ...(projectId ? [] : [tr.tasks.columns.project]), c.summary]}
            empty={rows.length === 0 && <EmptyState title={t.empty} />}>
            {rows.map((a) => (
              <tr key={a.id}>
                <Td className="whitespace-nowrap text-xs text-muted">{tarihSaat(a.ts)}</Td>
                <Td className="whitespace-nowrap text-xs">{a.actor_display ? `${a.actor_display} (${a.actor})` : actorText(a.actor_type, a.actor)}</Td>
                <Td title={a.action}><Badge>{actionKind(a.action)}</Badge></Td>
                {!projectId && <Td className="text-xs">{a.project_name ?? tr.common.dash}</Td>}
                <Td>{a.summary_tr}</Td>
              </tr>
            ))}
          </Table>
          {feed.data.next_before_id !== null && limit < 300 && (
            <button type="button" className="mt-2 text-xs text-accent hover:underline" onClick={() => setLimit(300)}>{t.more}</button>
          )}
        </>
      )}
    </Card>
  );
}

/** Faz 66: üye etkinlik ışığı. Yalnız kayıtlı son etkinlik zamanından; hiç yoksa "hiç" (çevrimiçi sayılmaz). */
function presence(at: string | null): "live" | "day" | "idle" | "never" {
  if (!at) return "never";
  const ago = Date.now() - new Date(at).getTime();
  return ago < 15 * 60_000 ? "live" : ago < 86_400_000 ? "day" : "idle";
}

export function TeamPage() {
  const can = useCan();
  const members = useTeamMembers();
  return (
    <Page>
      <PageHeader title={t.title} subtitle={t.subtitle} />
      {!can.server ? (
        <OffNote>{t.desktopOnly}</OffNote>
      ) : (
        <Card title={t.members}>
          {members.error ? <ErrorNote error={members.error} /> : !members.data ? <Spinner /> : (
            <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {members.data.map((m) => (
                <li key={m.id} className="rounded-lg border border-line p-3 text-sm">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <i className="hud-presence" data-state={presence(m.last_activity_at)} title={tr.hud.signals.presence[presence(m.last_activity_at)]}
                      role="img" aria-label={tr.hud.signals.presence[presence(m.last_activity_at)]} />
                    <span className="font-medium">{m.display_name || m.username}</span>
                    <Badge>{m.role_tr}</Badge>
                    {m.open_tasks > 0 && <Badge tone="info">{t.openTasks(m.open_tasks)}</Badge>}
                  </div>
                  <div className="mt-1 text-xs text-muted">
                    {`${t.lastActive}: ${m.last_activity_at ? once(m.last_activity_at) : t.never}`}
                    {m.github_login && <span className="font-mono">{` · ${m.github_login}`}</span>}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}
      <ActivityFeed title={t.feed} defaultSystem={!can.server} />
    </Page>
  );
}
