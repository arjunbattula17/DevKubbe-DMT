// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { Monitor, Smartphone, UserRound } from "lucide-react";
import type { ReactNode } from "react";
import { useMySessions } from "@/api/auth";
import { actions, useAction } from "@/api/hooks";
import { PasswordForm, useLogout } from "@/features/auth/AuthGate";
import { useAuth } from "@/features/auth/context";
import { Badge, Button, Card, EmptyState, ErrorNote, Page, PageHeader, Spinner, Table, Td } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { once, tarihSaat } from "@/lib/format";
import { describeUserAgent } from "@/lib/useragent";

function Row({ label, children }: { label: ReactNode; children: ReactNode }) {
  return (
    <div className="grid items-center gap-2 py-2 md:grid-cols-[220px_1fr]">
      <div className="text-sm text-muted">{label}</div>
      <div className="min-w-0 text-sm">{children}</div>
    </div>
  );
}

export function AccountPage() {
  const auth = useAuth();
  const sessions = useMySessions(auth.server);
  const revoke = useAction((id: number) => actions.del(`/api/auth/sessions/${id}`), [["mySessions"]]);
  const logout = useLogout();
  const a = tr.account;
  if (!auth.server || !auth.me) {
    return (
      <Page width="narrow">
        <PageHeader title={a.title} subtitle={a.subtitleLocal} />
        <Card>
          <EmptyState icon={<UserRound className="size-6" />} title={a.localOnly} hint={a.localOnlyHint} />
        </Card>
      </Page>
    );
  }
  const me = auth.me;
  return (
    <Page width="narrow">
      <PageHeader title={a.title} subtitle={a.subtitle} />
      <Card title={a.profile}>
        <Row label={a.username}>
          <span className="font-mono">{me.username}</span>
        </Row>
        <Row label={a.displayName}>{me.display_name || tr.common.dash}</Row>
        <Row label={a.role}>
          <Badge tone="accent">{tr.auth.roles[me.role] ?? me.role}</Badge>
        </Row>
        <Row label={a.twoFactor}>
          <span className="flex flex-wrap items-center gap-2">
            <Badge tone={me.recovery_codes_left < 3 ? "warn" : "ok"}>{a.twoFactorOn(me.recovery_codes_left)}</Badge>
            {me.recovery_codes_left < 3 && <span className="text-xs text-warn">{a.twoFactorLow}</span>}
          </span>
        </Row>
        <Row label={a.lastLogin}>{tarihSaat(me.last_login_at)}</Row>
      </Card>

      <Card title={a.password}>
        <div className="max-w-md">
          <PasswordForm username={me.username} onDone={() => void sessions.refetch()} />
        </div>
      </Card>

      <Card title={a.devices}>
        <p className="mb-3 text-sm text-muted">{a.devicesIntro}</p>
        <ErrorNote error={revoke.error} />
        <Table
          head={[a.device, a.ip, a.signedIn, a.lastSeen, a.expires, ""]}
          empty={
            sessions.error && !sessions.data ? <div className="p-3"><ErrorNote error={sessions.error} /></div>
            : !sessions.data ? <div className="px-3"><Spinner /></div>
            : sessions.data.length === 0 && <EmptyState title={a.noSessions} />
          }
        >
          {(sessions.data ?? []).map((s) => (
            <tr key={s.id}>
              <Td>
                <span className="flex items-center gap-2">
                  {s.kind === "desktop" ? <Monitor className="size-4 text-muted" /> : <Smartphone className="size-4 text-muted" />}
                  <span className="min-w-0">
                    <span className="block truncate text-sm">{s.device_name || describeUserAgent(s.user_agent) || a.kinds[s.kind]}</span>
                    <span className="block text-xs text-muted">{a.kinds[s.kind]}</span>
                  </span>
                  {s.current && <Badge tone="ok">{a.thisDevice}</Badge>}
                </span>
              </Td>
              <Td className="font-mono text-xs">{s.ip ?? tr.common.dash}</Td>
              <Td className="text-xs">{tarihSaat(s.created_at)}</Td>
              <Td className="text-xs">{once(s.last_seen_at)}</Td>
              <Td className="text-xs">{tarihSaat(s.expires_at)}</Td>
              <Td>
                {s.current ? (
                  <Button size="sm" variant="ghost" busy={logout.isPending} onClick={() => logout.mutate()}>
                    {tr.auth.logout}
                  </Button>
                ) : (
                  <Button size="sm" busy={revoke.isPending && revoke.variables === s.id} onClick={() => revoke.mutate(s.id)}>
                    {a.revoke}
                  </Button>
                )}
              </Td>
            </tr>
          ))}
        </Table>
      </Card>
    </Page>
  );
}
