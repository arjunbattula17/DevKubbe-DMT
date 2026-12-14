// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Claude (Faz 14, Faz 64'ten beri Ayarlar içinde): otomasyon anahtarı ve onay kuyruğu. Claude oturumları
 * ilgili sayfalardan ("Sorunu çöz", takvim "Görevi yap", Kontrol Kuyruğu "Claude'a incelet") başlatılır. */
import { useState } from "react";
import { useClaudeApprovals, useClaudeDecideApproval, useClaudeKillSwitch, useClaudeSetKillSwitch } from "@/api/hooks";
import type { ClaudeApproval } from "@/api/types";
import { Badge, Button, Card, ErrorNote, Page, PageHeader, Spinner, Textarea, type Tone } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { tarihSaat } from "@/lib/format";

const t = tr.claude;

function KillSwitchCard() {
  const killSwitch = useClaudeKillSwitch();
  const setKillSwitch = useClaudeSetKillSwitch();
  const enabled = Boolean(killSwitch.data?.automation_kill_switch);
  // Anahtar okunamadıysa kutu ve "otomasyon açık" ipucu çizilmez: ölçülmeyen güvenlik durumu kesin gösterilmez (kural 6).
  return (
    <Card title={t.killSwitch.title}>
      {!killSwitch.data ? (killSwitch.error ? <ErrorNote error={killSwitch.error} /> : <Spinner />) : (
        <>
          <label className="flex items-start gap-2">
            <input
              type="checkbox"
              className="mt-1"
              checked={enabled}
              onChange={(e) => setKillSwitch.mutate(e.target.checked)}
            />
            <span className="text-sm">
              {t.killSwitch.label}
              <p className="mt-1 text-xs text-muted">{enabled ? t.killSwitch.hintOn : t.killSwitch.hintOff}</p>
            </span>
          </label>
          <div className="mt-2"><ErrorNote error={setKillSwitch.error} /></div>
        </>
      )}
    </Card>
  );
}

const RISK_TONE: Record<string, Tone> = { A: "neutral", B: "warn", C: "bad" };

function ApprovalRow({ approval }: { approval: ClaudeApproval }) {
  const [note, setNote] = useState("");
  const decide = useClaudeDecideApproval();
  const noteRequired = approval.risk === "C";
  return (
    <li className="space-y-2 border-b border-line py-3 last:border-0">
      <div className="flex flex-wrap items-center gap-1.5 text-sm">
        <Badge tone={RISK_TONE[approval.risk] ?? "neutral"}>{approval.risk}</Badge>
        <Badge tone="neutral">{t.approvals.kind[approval.kind] ?? approval.kind}</Badge>
        <span className="font-medium">{approval.summary_tr}</span>
      </div>
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
        <span>{`${t.approvals.task}: ${approval.task_title_tr}`}</span>
        <span>{`${t.approvals.requestedAt}: ${tarihSaat(approval.requested_at)}`}</span>
        <span>{`${t.approvals.expiresAt}: ${tarihSaat(approval.expires_at)}`}</span>
      </div>
      <Textarea rows={2} placeholder={t.approvals.notePlaceholder} value={note} onChange={(e) => setNote(e.target.value)} />
      <div className="flex gap-2">
        <Button
          size="sm"
          variant="primary"
          busy={decide.isPending}
          disabled={noteRequired && !note.trim()}
          onClick={() => decide.mutate({ id: approval.id, decision: "approved", note_tr: note || undefined })}
        >
          {t.approvals.approve}
        </Button>
        <Button size="sm" variant="ghost" busy={decide.isPending} onClick={() => decide.mutate({ id: approval.id, decision: "rejected", note_tr: note || undefined })}>
          {t.approvals.reject}
        </Button>
      </div>
      <ErrorNote error={decide.error} />
    </li>
  );
}

function ApprovalsCard() {
  const approvals = useClaudeApprovals();
  return (
    <Card title={t.approvals.title}>
      {/* Eski liste dururken yenileme hata verirse liste kalır, hata üstünde görünür; liste hiç gelmediyse
          "onay bekleyen yok" yazılmaz. */}
      {approvals.data && <ErrorNote error={approvals.error} />}
      {!approvals.data ? (approvals.error ? <ErrorNote error={approvals.error} /> : <Spinner />) : approvals.data.length === 0 ? (
        <p className="text-sm text-muted">{t.approvals.empty}</p>
      ) : (
        <ul>
          {approvals.data.map((a) => <ApprovalRow key={a.id} approval={a} />)}
        </ul>
      )}
    </Card>
  );
}

export function ClaudePage() {
  return (
    <Page width="narrow">
      <PageHeader title={t.title} subtitle={t.intro} />
      <KillSwitchCard />
      <ApprovalsCard />
    </Page>
  );
}
