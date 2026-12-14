// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** GitHub okuma belirteci (Faz 43): git izlemenin push yapan hesabı doğrulaması ve sunucuda depo erişimi. */
import { useState } from "react";
import { actions, useAction, useGitHubStatus } from "@/api/hooks";
import { Badge, Button, Card, ErrorNote, Field, Input } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { once } from "@/lib/format";

const s = tr.settings;

export function GitHubCard() {
  const status = useGitHubStatus();
  const can = useCan();
  const [token, setToken] = useState("");
  const [test, setTest] = useState<{ ok: boolean; text: string } | null>(null);
  const save = useAction((tok: string) => actions.put("/api/git/github", { token: tok }), [["git", "github"]]);
  const remove = useAction(() => actions.del("/api/git/github"), [["git", "github"]]);
  const check = useAction(() => actions.post<{ ok: boolean; error?: string; rate?: { remaining: number | null } }>("/api/git/github/test"));
  const d = status.data;
  return (
    <Card title={s.sections.github}>
      <p className="mb-2 text-sm text-muted">{s.githubIntro}</p>
      {d && (
        <div className="mb-3 flex flex-wrap items-center gap-2 text-sm">
          {!d.configured ? <Badge>{s.githubNone}</Badge>
            : d.usable ? <Badge tone="ok">{s.githubSet(once(d.updated_at))}</Badge>
            : <Badge tone="warn">{s.githubUnusable}</Badge>}
          {d.watching && <span className="text-xs text-muted">{s.githubRepos(d.repos, d.repo_errors)}</span>}
          {d.snapshot_errors > 0 && <Badge tone="warn">{s.githubSnapshotErrors(d.snapshot_errors)}</Badge>}
          {test && <Badge tone={test.ok ? "ok" : "bad"}>{test.text}</Badge>}
        </div>
      )}
      {can.admin ? (
        <>
          <p className="mb-2 text-xs text-muted">{s.githubHowTo}</p>
          <div className="flex flex-wrap items-end gap-2">
            <Field label={s.githubToken}>
              <Input type="password" autoComplete="off" className="w-80" value={token} onChange={(e) => setToken(e.target.value)} />
            </Field>
            <Button variant="primary" disabled={token.trim().length < 20} busy={save.isPending}
              onClick={() => save.mutate(token.trim(), { onSuccess: () => { setToken(""); setTest(null); } })}>
              {s.githubSave}
            </Button>
            {d?.configured && (
              <>
                <Button busy={check.isPending}
                  onClick={() => check.mutate(undefined, {
                    onSuccess: (r) => setTest({ ok: r.ok, text: r.ok ? s.githubTestOk(r.rate?.remaining ?? null) : (r.error ?? s.credTestFail) }),
                  })}>
                  {s.githubTest}
                </Button>
                <Button variant="ghost" busy={remove.isPending} onClick={() => remove.mutate(undefined, { onSuccess: () => setTest(null) })}>
                  {s.githubRemove}
                </Button>
              </>
            )}
          </div>
        </>
      ) : (
        <p className="text-xs text-muted">{s.githubAdminOnly}</p>
      )}
      <div className="mt-2"><ErrorNote error={save.error ?? remove.error ?? check.error} /></div>
    </Card>
  );
}
