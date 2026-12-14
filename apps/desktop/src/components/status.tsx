// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Durum rozetleri: iş, sağlık, proje, önem. */
import type { HealthStatus, JobStatus } from "@/api/types";
import { tr } from "@/i18n/tr";
import { Badge, type Tone } from "./ui";

const JOB_TONE: Record<string, Tone> = {
  queued: "neutral",
  running: "info",
  completed: "ok",
  failed: "bad",
  retrying: "warn",
  cancelled: "neutral",
  interrupted: "warn",
  cancelling: "warn",
};

export function JobStatusBadge({ status }: { status: JobStatus | string }) {
  return <Badge tone={JOB_TONE[status] ?? "neutral"}>{tr.status.job[status] ?? status}</Badge>;
}

const HEALTH_TONE: Record<HealthStatus, Tone> = {
  ok: "ok",
  warning: "warn",
  error: "bad",
  pending_phase: "neutral",
  not_configured: "neutral",
};

export function HealthBadge({ status }: { status: HealthStatus }) {
  return <Badge tone={HEALTH_TONE[status]}>{tr.status.health[status]}</Badge>;
}

export function ProjectStatusBadge({ status }: { status: string }) {
  const tone: Tone = status === "active" ? "ok" : status === "paused" ? "warn" : "neutral";
  return <Badge tone={tone}>{tr.status.project[status] ?? status}</Badge>;
}

const NOTIFY_TONE: Record<string, Tone> = { info: "info", success: "ok", warning: "warn", error: "bad", critical: "critical" };

export function SeverityBadge({ severity }: { severity: string }) {
  return <Badge tone={NOTIFY_TONE[severity] ?? "neutral"}>{tr.status.severity[severity] ?? severity}</Badge>;
}

/** Kural, bulgu, görev ve sitemap önem derecesi → rozet tonu. Kritik dolu kırmızı, yüksek açık kırmızı (ayırt edilir). */
const RULE_SEVERITY_TONE: Record<string, Tone> = { critical: "critical", high: "bad", medium: "warn", low: "info", info: "neutral" };

export function severityTone(severity: string): Tone {
  return RULE_SEVERITY_TONE[severity] ?? "neutral";
}

/** Bu sürümde çalışmayan özellik (ör. proje klonu gerektiren dedektör): asla "hazır" gösterilmez. */
export function UnavailableBadge({ title }: { title?: string }) {
  return (
    <Badge tone="neutral" title={title}>
      {tr.common.notInThisVersion}
    </Badge>
  );
}
