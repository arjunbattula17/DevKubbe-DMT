// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { Bot, Copy, FolderKanban, GitBranch, KeyRound, Plus, ShieldOff, UserCheck, UserX } from "lucide-react";
import { useState } from "react";
import { useAgents, useUsers } from "@/api/auth";
import { actions, useAction, useProjects, useSetUserProjects, useUserProjects } from "@/api/hooks";
import type { AgentRow, Role, UserRow } from "@/api/types";
import { capLabel } from "@/features/system/ServerCards";
import { isAdmin, useAuth } from "@/features/auth/context";
import { Badge, Button, Card, Dialog, EmptyState, ErrorNote, Field, Input, Page, PageHeader, Select, Spinner, Switch, Table, Td, Textarea } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { once, tarihSaat } from "@/lib/format";

const ROLES: Role[] = ["admin", "editor", "viewer"];
const ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789";

/** Tarayıcının güvenli rastgele üreteciyle geçici parola: 4×4 karakter (politikayı karşılar). */
export function generatePassword(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  const chars = Array.from(bytes, (b) => ALPHABET[b % ALPHABET.length]);
  return [0, 4, 8, 12].map((i) => chars.slice(i, i + 4).join("")).join("-");
}

interface Secret {
  title: string;
  value: string;
  hint: string;
}

function SecretDialog({ secret, onClose }: { secret: Secret | null; onClose: () => void }) {
  const [copied, setCopied] = useState(false);
  return (
    <Dialog
      open={secret !== null}
      onClose={() => {
        setCopied(false);
        onClose();
      }}
      title={tr.users.secretTitle}
      footer={
        <>
          <Button icon={<Copy className="size-4" />} onClick={() => void navigator.clipboard?.writeText(secret?.value ?? "").then(() => setCopied(true))}>
            {copied ? tr.auth.copied : tr.common.copyValue}
          </Button>
          <Button variant="primary" onClick={onClose}>
            {tr.common.close}
          </Button>
        </>
      }
    >
      {secret && (
        <div className="space-y-3">
          <p className="text-sm font-medium">{secret.title}</p>
          <code className="block break-all rounded-lg bg-panel-2 px-3 py-2 font-mono text-sm">{secret.value}</code>
          <p className="text-sm text-muted">{secret.hint}</p>
        </div>
      )}
    </Dialog>
  );
}

function NewUserDialog({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: (u: UserRow, password: string) => void }) {
  const [f, setF] = useState({ username: "", display_name: "", role: "editor" as Role, password: generatePassword() });
  const create = useAction(
    () => actions.post<UserRow>("/api/users", { ...f, username: f.username.trim(), display_name: f.display_name.trim() || null }),
    [["users"]],
  );
  const u = tr.users;
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={u.newTitle}
      footer={
        <>
          <Button onClick={onClose}>{tr.common.cancel}</Button>
          <Button
            variant="primary"
            busy={create.isPending}
            disabled={f.username.trim().length < 3 || f.password.length < 12}
            onClick={() =>
              create.mutate(undefined, {
                onSuccess: (user) => {
                  onCreated(user, f.password);
                  setF({ username: "", display_name: "", role: "editor", password: generatePassword() });
                  create.reset();
                },
              })
            }
          >
            {u.create}
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <Field label={u.newUsername} hint={u.newUsernameHint}>
          <Input autoFocus value={f.username} onChange={(e) => setF({ ...f, username: e.target.value })} />
        </Field>
        <Field label={u.newDisplayName}>
          <Input value={f.display_name} onChange={(e) => setF({ ...f, display_name: e.target.value })} />
        </Field>
        <Field label={u.newRole} hint={u.roleHelp}>
          <Select value={f.role} onChange={(e) => setF({ ...f, role: e.target.value as Role })}>
            {ROLES.map((r) => (
              <option key={r} value={r}>
                {tr.auth.roles[r]}
              </option>
            ))}
          </Select>
        </Field>
        <Field label={u.newPassword} hint={u.newPasswordHint}>
          <div className="flex gap-2">
            <Input className="font-mono" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} />
            <Button type="button" className="shrink-0 whitespace-nowrap" icon={<KeyRound className="size-4" />} onClick={() => setF({ ...f, password: generatePassword() })}>
              {u.generate}
            </Button>
          </div>
        </Field>
        <ErrorNote error={create.error} />
      </div>
    </Dialog>
  );
}

/** Commit'leri kişiye bağlayan GitHub hesabı ve git e-postaları (Faz 41). */
/** Faz 42: kişinin görebileceği projeler (tümü ya da seçilenler). Yönetici her zaman tümünü görür. */
function ProjectAccessDialog({ user, onClose }: { user: UserRow | null; onClose: () => void }) {
  const access = useUserProjects(user?.id ?? null);
  const projects = useProjects();
  const save = useSetUserProjects();
  const [all, setAll] = useState(true);
  const [ids, setIds] = useState<Set<number>>(new Set());
  const [loadedFor, setLoadedFor] = useState<number | null>(null);
  if (user && access.data && access.data.user_id === user.id && loadedFor !== user.id) {
    setLoadedFor(user.id);
    setAll(access.data.all_projects);
    setIds(new Set(access.data.project_ids));
  }
  const u = tr.users;
  const close = () => {
    setLoadedFor(null);
    save.reset();
    onClose();
  };
  const toggle = (id: number) => {
    const next = new Set(ids);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setIds(next);
  };
  const admin = user?.role === "admin";
  return (
    <Dialog
      open={user !== null}
      onClose={close}
      title={user ? u.projectsTitle(user.display_name || user.username) : ""}
      footer={
        <>
          <Button onClick={close}>{tr.common.cancel}</Button>
          <Button
            variant="primary"
            busy={save.isPending}
            disabled={admin || loadedFor === null || (!all && ids.size === 0)}
            onClick={() => user && save.mutate({ userId: user.id, allProjects: all, projectIds: [...ids] }, { onSuccess: close })}
          >
            {u.projectsSave}
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <p className="text-sm text-muted">{u.projectsIntro}</p>
        {admin ? <p className="text-sm">{u.projectsAdminNote}</p> : loadedFor === null ? <Spinner /> : (
          <>
            <label className="flex items-center gap-2 text-sm">
              <Switch checked={all} onChange={setAll} label={u.projectsAllLabel} />
              {u.projectsAllLabel}
            </label>
            {!all && (
              <ul className="max-h-72 space-y-1 overflow-auto rounded border border-line p-2">
                {(projects.data ?? []).map((p) => (
                  <li key={p.id}>
                    <label className="flex items-center gap-2 text-sm">
                      <input type="checkbox" checked={ids.has(p.id)} onChange={() => toggle(p.id)} />
                      {p.name}
                    </label>
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
        <ErrorNote error={access.error ?? save.error} />
      </div>
    </Dialog>
  );
}

function GitIdentityDialog({ user, onClose }: { user: UserRow | null; onClose: () => void }) {
  const [login, setLogin] = useState("");
  const [emails, setEmails] = useState("");
  const [loadedFor, setLoadedFor] = useState<number | null>(null);
  if (user && loadedFor !== user.id) {
    setLoadedFor(user.id);
    setLogin(user.github_login ?? "");
    setEmails(user.git_emails.join("\n"));
  }
  const save = useAction(
    () =>
      actions.patch(`/api/users/${user?.id ?? 0}`, {
        github_login: login.trim(),
        git_emails: emails.split(/[\s,;]+/).map((e) => e.trim()).filter(Boolean),
      }),
    [["users"]],
  );
  const u = tr.users;
  const close = () => {
    setLoadedFor(null);
    save.reset();
    onClose();
  };
  return (
    <Dialog
      open={user !== null}
      onClose={close}
      title={user ? u.gitTitle(user.display_name || user.username) : ""}
      footer={
        <>
          <Button onClick={close}>{tr.common.cancel}</Button>
          <Button variant="primary" busy={save.isPending} onClick={() => save.mutate(undefined, { onSuccess: close })}>
            {u.gitSave}
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <p className="text-sm text-muted">{u.gitIntro}</p>
        <Field label={u.gitLogin}>
          <Input autoFocus value={login} placeholder={u.gitLoginPlaceholder} onChange={(e) => setLogin(e.target.value)} />
        </Field>
        <Field label={u.gitEmails} hint={u.gitEmailsHint}>
          <Textarea rows={3} className="font-mono" value={emails} onChange={(e) => setEmails(e.target.value)} />
        </Field>
        <ErrorNote error={save.error} />
      </div>
    </Dialog>
  );
}

const GRANTABLE = ["repo:*", "claude", "uitest", "chrome-gsc", "legacy-gsc"];

/** Yönetici: ajana verilen yetkiler (kullanılabilir = verilen ∩ bilgisayarın bildirdiği). */
function AgentCapsDialog({ agent, onClose }: { agent: AgentRow | null; onClose: () => void }) {
  const [caps, setCaps] = useState<Set<string>>(new Set());
  const [loadedFor, setLoadedFor] = useState<number | null>(null);
  if (agent && loadedFor !== agent.id) {
    setLoadedFor(agent.id);
    setCaps(new Set(agent.capabilities));
  }
  const save = useAction(() => actions.put(`/api/agents/${agent?.id ?? 0}/capabilities`, { capabilities: [...caps] }), [["agents"]]);
  const u = tr.users;
  const close = () => {
    setLoadedFor(null);
    save.reset();
    onClose();
  };
  const reported = agent?.reported ?? [];
  const reportedRepos = reported.filter((c) => c.startsWith("repo:") && c !== "repo:*");
  return (
    <Dialog
      open={agent !== null}
      onClose={close}
      title={agent ? u.agentCapsTitle(agent.name) : ""}
      footer={
        <>
          <Button onClick={close}>{tr.common.cancel}</Button>
          <Button variant="primary" busy={save.isPending} onClick={() => save.mutate(undefined, { onSuccess: close })}>
            {tr.common.save}
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <p className="text-sm text-muted">{u.agentCapsIntro}</p>
        <div className="divide-y divide-line">
          {GRANTABLE.map((cap) => (
            <div key={cap} className="flex items-center justify-between gap-3 py-2">
              <div>
                <div className="text-sm font-medium">{capLabel(cap)}</div>
                {reported.some((r) => r === cap || (cap === "repo:*" && r.startsWith("repo:"))) && <div className="text-caption text-muted">{u.agentCapsReported}</div>}
              </div>
              <Switch
                label={capLabel(cap)}
                checked={caps.has(cap)}
                onChange={(on) => {
                  const next = new Set(caps);
                  if (on) next.add(cap);
                  else next.delete(cap);
                  setCaps(next);
                }}
              />
            </div>
          ))}
        </div>
        {reportedRepos.length > 0 && (
          <div>
            <div className="mb-1 text-xs text-muted">{u.agentCapsReported}</div>
            <div className="flex flex-wrap gap-1">{reportedRepos.map((c) => <Badge key={c}>{capLabel(c)}</Badge>)}</div>
          </div>
        )}
        {(agent?.usable ?? []).length > 0 && (
          <div>
            <div className="mb-1 text-xs text-muted">{u.agentCapsUsable}</div>
            <div className="flex flex-wrap gap-1">{agent?.usable.map((c) => <Badge key={c} tone="ok">{capLabel(c)}</Badge>)}</div>
          </div>
        )}
        <ErrorNote error={save.error} />
      </div>
    </Dialog>
  );
}

export function UsersPage() {
  const auth = useAuth();
  const allowed = auth.server && isAdmin(auth);
  const users = useUsers(allowed);
  const agents = useAgents(allowed);
  const [creating, setCreating] = useState(false);
  const [secret, setSecret] = useState<Secret | null>(null);
  const [agentName, setAgentName] = useState("");
  const [gitUser, setGitUser] = useState<UserRow | null>(null);
  const [projectsUser, setProjectsUser] = useState<UserRow | null>(null);
  const [capsAgent, setCapsAgent] = useState<AgentRow | null>(null);
  const update = useAction(({ id, body }: { id: number; body: Record<string, unknown> }) => actions.patch(`/api/users/${id}`, body), [["users"]]);
  const resetPassword = useAction((id: number) => actions.post<{ temporary_password: string }>(`/api/users/${id}/reset-password`), [["users"]]);
  const reset2fa = useAction((id: number) => actions.post(`/api/users/${id}/reset-2fa`), [["users"]]);
  const revokeAgent = useAction((id: number) => actions.post(`/api/agents/revoke/${id}`), [["agents"]]);
  const newAgent = useAction(
    (name: string) => actions.post<{ agent_id: number; token: string }>("/api/agents/register", { name, capabilities: ["legacy-gsc"] }),
    [["agents"]],
  );
  const u = tr.users;
  const c = u.columns;

  if (!allowed) return <EmptyState title={u.adminOnly} />;

  return (
    <Page>
      <PageHeader
        title={u.title}
        subtitle={u.subtitle}
        actions={
          <Button variant="primary" icon={<Plus className="size-4" />} onClick={() => setCreating(true)}>
            {u.add}
          </Button>
        }
      />
      <ErrorNote error={update.error ?? resetPassword.error ?? reset2fa.error} />
      <Table
        head={[c.user, c.role, c.twoFactor, c.status, c.lastLogin, c.sessions, c.git, c.actions]}
        empty={
          users.error ? <div className="p-3"><ErrorNote error={users.error} /></div>
          : !users.data ? <div className="px-3"><Spinner /></div>
          : users.data.length === 0 && <EmptyState title={u.empty} />
        }
      >
        {(users.data ?? []).map((user) => {
          const self = user.id === auth.me?.id;
          return (
            <tr key={user.id}>
              <Td>
                <div className="font-medium">
                  {user.display_name || user.username}
                  {self && <span className="ml-1 text-xs text-muted">{u.you}</span>}
                </div>
                <div className="font-mono text-xs text-muted">{user.username}</div>
              </Td>
              <Td>
                <Select
                  className="w-44"
                  value={user.role}
                  disabled={update.isPending}
                  onChange={(e) => update.mutate({ id: user.id, body: { role: e.target.value } })}
                >
                  {ROLES.map((r) => (
                    <option key={r} value={r}>
                      {tr.auth.roles[r]}
                    </option>
                  ))}
                </Select>
              </Td>
              <Td>{user.totp_enabled ? <Badge tone="ok">{u.on}</Badge> : <Badge tone="warn">{u.off}</Badge>}</Td>
              <Td>
                <div className="flex flex-col items-start gap-1">
                  {user.disabled_at ? <Badge tone="bad">{u.disabled}</Badge> : <Badge tone="ok">{u.active}</Badge>}
                  {user.must_change_password && <Badge tone="warn">{u.mustChange}</Badge>}
                </div>
              </Td>
              <Td className="text-xs">{tarihSaat(user.last_login_at)}</Td>
              <Td>{user.active_sessions}</Td>
              <Td className="text-xs">
                {user.github_login || user.git_emails.length > 0 ? (
                  <div className="space-y-0.5">
                    {user.github_login && <div className="font-mono">{`@${user.github_login}`}</div>}
                    {user.git_emails.map((e) => (
                      <div key={e} className="font-mono text-muted">{e}</div>
                    ))}
                  </div>
                ) : (
                  <span className="text-muted">{u.gitNone}</span>
                )}
              </Td>
              <Td>
                <div className="flex flex-wrap gap-1.5">
                  <Button size="sm" icon={<GitBranch className="size-3.5" />} onClick={() => setGitUser(user)}>
                    {u.gitEdit}
                  </Button>
                  {user.role !== "admin" && (
                    <Button size="sm" icon={<FolderKanban className="size-3.5" />} onClick={() => setProjectsUser(user)}>
                      {u.projectsEdit}
                    </Button>
                  )}
                  <Button
                    size="sm"
                    icon={<KeyRound className="size-3.5" />}
                    onClick={() => {
                      if (!window.confirm(u.confirmResetPassword(user.username))) return;
                      resetPassword.mutate(user.id, {
                        onSuccess: (r) =>
                          setSecret({ title: u.tempPasswordCreated(user.username), value: r.temporary_password, hint: u.tempPasswordHint }),
                      });
                    }}
                  >
                    {u.resetPassword}
                  </Button>
                  <Button
                    size="sm"
                    icon={<ShieldOff className="size-3.5" />}
                    disabled={!user.totp_enabled}
                    onClick={() => {
                      if (window.confirm(u.confirmReset2fa(user.username))) reset2fa.mutate(user.id);
                    }}
                  >
                    {u.reset2fa}
                  </Button>
                  {user.disabled_at ? (
                    <Button size="sm" icon={<UserCheck className="size-3.5" />} onClick={() => update.mutate({ id: user.id, body: { disabled: false } })}>
                      {u.enable}
                    </Button>
                  ) : (
                    <Button
                      size="sm"
                      variant="ghost"
                      icon={<UserX className="size-3.5" />}
                      disabled={self}
                      onClick={() => {
                        if (window.confirm(u.confirmDisable(user.username))) update.mutate({ id: user.id, body: { disabled: true } });
                      }}
                    >
                      {u.disable}
                    </Button>
                  )}
                </div>
              </Td>
            </tr>
          );
        })}
      </Table>

      <Card title={u.agentsTitle}>
        <p className="mb-3 text-sm text-muted">{u.agentsIntro}</p>
        <ErrorNote error={revokeAgent.error ?? newAgent.error} />
        <Table
          head={[u.agentColumns.name, u.agentColumns.owner, u.agentColumns.caps, u.agentColumns.version, u.agentColumns.seen, u.agentColumns.status, ""]}
          empty={
            agents.error && !agents.data ? <div className="p-3"><ErrorNote error={agents.error} /></div>
            : !agents.data ? <div className="px-3"><Spinner /></div>
            : agents.data.length === 0 && <EmptyState icon={<Bot className="size-7" />} title={u.noAgents} />
          }
        >
          {(agents.data ?? []).map((ag) => (
            <tr key={ag.id}>
              <Td className="font-medium">{ag.name}</Td>
              <Td className="text-xs">{ag.display_name || ag.username}</Td>
              <Td>
                <div className="flex flex-wrap gap-1">
                  {ag.capabilities.length === 0 ? tr.common.dash : ag.capabilities.map((cap) => (
                        <Badge key={cap} tone={ag.usable.some((x) => x === cap || (cap === "repo:*" && x.startsWith("repo:"))) ? "ok" : undefined}>
                          {capLabel(cap)}
                        </Badge>
                      ))}
                </div>
              </Td>
              <Td className="font-mono text-xs">{ag.version ?? tr.common.dash}</Td>
              <Td className="text-xs">{once(ag.last_seen_at)}</Td>
              <Td>
                {ag.revoked_at ? (
                  <Badge>{u.agentRevoked}</Badge>
                ) : ag.online ? (
                  <Badge tone="ok">{u.agentOnline}</Badge>
                ) : (
                  <Badge tone="warn">{u.agentOffline}</Badge>
                )}
              </Td>
              <Td>
                {!ag.revoked_at && (
                  <div className="flex gap-1">
                    <Button size="sm" onClick={() => setCapsAgent(ag)}>
                      {u.agentCapsEdit}
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => {
                        if (window.confirm(u.confirmRevokeAgent(ag.name))) revokeAgent.mutate(ag.id);
                      }}
                    >
                      {u.agentRevoke}
                    </Button>
                  </div>
                )}
              </Td>
            </tr>
          ))}
        </Table>
        <div className="mt-4 flex flex-wrap items-end gap-2">
          <Field label={u.agentName}>
            <Input className="w-72" placeholder={u.agentNamePlaceholder} value={agentName} onChange={(e) => setAgentName(e.target.value)} />
          </Field>
          <Button
            icon={<Bot className="size-4" />}
            disabled={!agentName.trim()}
            busy={newAgent.isPending}
            onClick={() =>
              newAgent.mutate(agentName.trim(), {
                onSuccess: (r) => {
                  setAgentName("");
                  setSecret({ title: u.agentTokenTitle, value: r.token, hint: u.agentTokenHint });
                },
              })
            }
          >
            {u.agentNew}
          </Button>
        </div>
      </Card>

      <NewUserDialog
        open={creating}
        onClose={() => setCreating(false)}
        onCreated={(user, password) => {
          setCreating(false);
          setSecret({ title: u.tempPasswordCreated(user.username), value: password, hint: u.tempPasswordHint });
        }}
      />
      <SecretDialog secret={secret} onClose={() => setSecret(null)} />
      <GitIdentityDialog user={gitUser} onClose={() => setGitUser(null)} />
      <ProjectAccessDialog user={projectsUser} onClose={() => setProjectsUser(null)} />
      <AgentCapsDialog agent={capsAgent} onClose={() => setCapsAgent(null)} />
    </Page>
  );
}
