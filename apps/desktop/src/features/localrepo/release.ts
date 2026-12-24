// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Yayın Merkezi: yerel depo durumu ile Coolify uygulamalarını proje başına birleştirir ve önem sırasına dizer. */
import type { CoolifyApp, CoolifyDeployment, LocalRepoPending, LocalRepoRow } from "@/api/types";
import { tr } from "@/i18n/tr";
import { LOCALE } from "@/i18n/lang";

export type Level = "bad" | "active" | "warn" | "ok";
export type Filter = "all" | "problem" | "push" | "pull" | "deploying" | "drift";

export interface ReleaseRow {
  id: number;
  name: string;
  repo: LocalRepoRow | null;
  apps: CoolifyApp[];
  level: Level;
  push: boolean;
  pull: boolean;
  deploying: boolean;
  drift: string[];
}

const ORDER: Record<Level, number> = { bad: 0, active: 1, warn: 2, ok: 3 };

/** Hiç deploy edilmemiş ve kapalı uygulama: eski/kullanılmayan kayıt, sorun değil uyarı. */
export const isDeadApp = (a: CoolifyApp) => a.bad && !a.deployments.length;

/** "Yeniden dağıt" seçilebilen uygulamalar: hiç deploy edilmemiş eski/kapalı kayıtlar dışındakiler. */
export const redeployable = (apps: CoolifyApp[]) => apps.filter((a) => !isDeadApp(a));

/** Bu kadar dakikadan uzun süren deploy takılmış sayılır (normali 2-8 dk). 2026-11-23: sunucu diski dolunca Coolify'ın
 * işi build ortasında öldü, kayıt 3,5 saat "sürüyor"da kaldı; DevKubbe bunu "Deploy sürüyor" diye gösterdi. */
export const STUCK_MINUTES = 30;

/** Takılmış deploy'un kaç dakikadır sürdüğü; takılmamışsa `null`. */
export function stuckMinutes(d: CoolifyDeployment | null | undefined, now = Date.now()): number | null {
  if (!d || (d.status !== "queued" && d.status !== "in_progress") || !d.created_at) return null;
  const started = Date.parse(d.created_at);
  if (Number.isNaN(started)) return null;
  const min = Math.floor((now - started) / 60_000);
  return min >= STUCK_MINUTES ? min : null;
}

export const appProblem = (a: CoolifyApp) =>
  a.latest?.status === "failed" || (a.bad && a.deployments.length > 0) || stuckMinutes(a.latest) !== null;

/** Yerel deponun push'u Coolify'daki son deploy'la karşılaştırılır. */
export function appDrift(app: CoolifyApp, row: LocalRepoRow | null): string[] {
  const s = tr.coolify;
  if (!row) return [];
  const out: string[] = [];
  const sha = row.upstream_sha;
  const last = app.latest?.commit_sha;
  const sameCommit = !!sha && !!last && last !== "HEAD" && (sha.startsWith(last) || last.startsWith(sha));
  // Depo adı farklı ama canlıdaki commit son push'la aynıysa iki ad aynı depoya çıkıyordur (GitHub'da taşınan
  // depo eski adından yönlendirilir): push canlıyı etkiliyor, uyarı gereksiz.
  if (app.repo && row.remote_repo && app.repo !== row.remote_repo && !sameCommit) out.push(s.repoMismatch(app.repo, row.remote_repo));
  const localBranch = row.upstream?.split("/").slice(1).join("/");
  if (app.git_branch && localBranch && app.git_branch !== localBranch) out.push(s.branchMismatch(app.git_branch, localBranch));
  if (!out.length && sha && !app.active && last && last !== "HEAD" && !sameCommit) {
    out.push(s.notDeployed(sha));
  }
  return out;
}

/** Menü rozeti için commit/push bekleyen depolar (Yayın Merkezi "Push" süzgeciyle aynı koşul: hatasız ve bekleyen). */
export function pushWaiting(local: LocalRepoPending | undefined): { projects: number; commits: number; dirty: number } {
  const rows = (local?.repos ?? []).filter((r) => r.pending && !r.error);
  return {
    projects: rows.length,
    commits: rows.reduce((sum, r) => sum + r.ahead, 0),
    dirty: rows.filter((r) => r.dirty_count > 0).length,
  };
}

/** Henüz hiç commit'i ve uzak dalı olmayan yeni depo: gönderilecek bir şey yok, sorun da değil. */
export const isNewRepo = (repo: LocalRepoRow): boolean => !!repo.no_commits && !repo.upstream;

export function buildRows(local: LocalRepoPending | undefined, apps: CoolifyApp[]): { rows: ReleaseRow[]; noPath: { project_id: number; name: string }[] } {
  const byProject = new Map<number, CoolifyApp[]>();
  for (const a of apps) if (a.project_id !== null && a.link_mode !== "ignored") byProject.set(a.project_id, [...(byProject.get(a.project_id) ?? []), a]);

  const make = (id: number, name: string, repo: LocalRepoRow | null): ReleaseRow => {
    const mine = byProject.get(id) ?? [];
    const drift = mine.flatMap((a) => appDrift(a, repo));
    const usable = !!repo && !repo.error && !repo.fetch_error;
    const row: ReleaseRow = {
      id, name, repo, apps: mine, drift,
      push: usable && repo.pending,
      pull: usable && repo.behind > 0,
      deploying: mine.some((a) => a.active),
      level: "ok",
    };
    if (repo?.error || repo?.fetch_error || mine.some(appProblem)) row.level = "bad";
    else if (row.deploying) row.level = "active";
    else if (row.push || row.pull || drift.length || mine.some(isDeadApp)) row.level = "warn";
    return row;
  };

  const rows = (local?.repos ?? []).map((r) => make(r.project_id, r.name, r));
  const noPath: { project_id: number; name: string }[] = [];
  for (const u of local?.unconfigured ?? []) {
    if (byProject.has(u.project_id)) rows.push(make(u.project_id, u.name, null));
    else noPath.push(u);
  }
  rows.sort((a, b) => ORDER[a.level] - ORDER[b.level] || a.name.localeCompare(b.name, LOCALE));
  return { rows, noPath };
}

export function matches(row: ReleaseRow, f: Filter): boolean {
  switch (f) {
    case "problem": return row.level === "bad";
    case "push": return row.push;
    case "pull": return row.pull;
    case "deploying": return row.deploying;
    case "drift": return row.drift.length > 0;
    default: return true;
  }
}

/** Kenar çubuğu rozeti: başarısız deploy ya da çalışırken duran uygulama sayısı. */
export const problemCount = (apps: CoolifyApp[]) =>
  apps.filter((a) => appProblem(a) && !a.project_hidden && a.link_mode !== "ignored").length;
