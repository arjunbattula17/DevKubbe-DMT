// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Yayın hattı: duraklar gerçek veriden çizilir; ölçülmemiş durak "—" ve soluk kalır; durağa basmak süzgeç seçer. */
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { CoolifyApp, LocalRepoRow } from "@/api/types";
import { buildRows } from "./release";
import { type PipeContext, ReleasePipeline, rowLights } from "./ReleasePipeline";

const repo = (over: Partial<LocalRepoRow> = {}): LocalRepoRow => ({
  project_id: 1, slug: "p", name: "Örnek Seyahat", path: "C:/p", branch: "main", upstream: "origin/main",
  upstream_sha: "abcdef1234", remote_repo: "ornek-kullanici/p", ahead: 0, behind: 0, dirty_count: 0,
  dirty_files: [], pending: false, error: null, fetched: true, fetch_error: null, ...over,
});

const app = (over: Partial<CoolifyApp> = {}): CoolifyApp => ({
  id: 10, server_id: 1, server_name: "hetzner", uuid: "u", name: "ornekseyahat", short_name: "ornekseyahat", fqdn: null,
  git_repository: null, repo: "ornek-kullanici/p", git_branch: "main", status: "running", bad: false, project_id: 1,
  project_name: "Örnek Seyahat", match_reason: null, url: "https://c/x", active: false,
  latest: { deployment_uuid: "d1", status: "finished", commit_sha: "abcdef1234", commit_message: null, created_at: null, finished_at: null, log_tail: null, url: null },
  deployments: [{ deployment_uuid: "d1", status: "finished", commit_sha: "abcdef1234", commit_message: null, created_at: null, finished_at: null, log_tail: null, url: null }],
  ...over,
});

const ctx = (over: Partial<PipeContext> = {}): PipeContext => ({ remotePending: false, livePending: false, configured: true, queued: new Set(), ...over });

afterEach(cleanup);

describe("Yayın hattı", () => {
  it("gerçek veriden durak sayıları ve proje ışıkları çizer", () => {
    const local = { repos: [repo({ dirty_count: 3, pending: true }), repo({ project_id: 2, name: "Örnek Gezi", ahead: 2, pending: true })], unconfigured: [] };
    const { rows } = buildRows(local, [app()]);
    const { container } = render(<ReleasePipeline rows={rows} trains={[]} ctx={ctx()} filter="all" />);
    const value = (k: string) => container.querySelector(`[data-stage="${k}"] .rel-station-value`)?.textContent;
    expect(value("local")).toBe("2");
    expect(value("commit")).toBe("1");
    expect(value("push")).toBe("1");
    expect(value("live")).toBe("1");
    expect(screen.getByText("3 dosya bekliyor")).toBeTruthy();
    expect(container.querySelectorAll('[data-stage="commit"] .rel-lights i[data-light="dirty"]')).toHaveLength(1);
    expect(container.querySelector('.rel-belt[data-state="warn"]')).toBeTruthy();
  });

  it("Coolify okunmadıysa canlı ve Coolify durakları '—', bant ölçülmedi; uydurma 'sorun yok' yok", () => {
    const { rows } = buildRows({ repos: [repo()], unconfigured: [] }, []);
    const { container } = render(<ReleasePipeline rows={rows} trains={[]} ctx={ctx({ livePending: true })} filter="all" />);
    const live = container.querySelector('[data-stage="live"]');
    expect(live?.getAttribute("data-tone")).toBe("unknown");
    expect(live?.querySelector(".rel-station-value")?.textContent).toBe("—");
    expect(container.querySelectorAll('[data-stage="live"] .rel-lights i')).toHaveLength(0);
    expect(container.querySelectorAll('.rel-belt[data-state="unknown"]').length).toBeGreaterThan(0);
    expect(container.querySelector('.rel-belt[data-state="on"]')).toBeNull();
  });

  it("hiç commit'i olmayan yeni depo sorun sayılmaz: gönderim ışıkları yanmaz", () => {
    const fresh = repo({ no_commits: true, upstream: null, upstream_sha: null, remote_repo: null, dirty_count: 2 });
    const { rows } = buildRows({ repos: [fresh], unconfigured: [] }, []);
    expect(rows[0]).toMatchObject({ level: "ok", push: false });
    expect(rowLights(rows[0] as (typeof rows)[number], ctx())).toMatchObject({ local: "ok", commit: "off", push: "off" });
  });

  it("durağa basınca ilgili süzgeç seçilir, yeniden basınca kaldırılır", () => {
    const { rows } = buildRows({ repos: [repo({ ahead: 1, pending: true })], unconfigured: [] }, [app({ active: true })]);
    const pick = vi.fn();
    const { container, rerender } = render(<ReleasePipeline rows={rows} trains={[]} ctx={ctx()} filter="all" onPick={pick} />);
    fireEvent.click(container.querySelector('[data-stage="coolify"]')!);
    expect(pick).toHaveBeenLastCalledWith("deploying");
    rerender(<ReleasePipeline rows={rows} trains={[]} ctx={ctx()} filter="deploying" onPick={pick} />);
    fireEvent.click(container.querySelector('[data-stage="coolify"]')!);
    expect(pick).toHaveBeenLastCalledWith("all");
  });

  it("satır durumu: deploy sürüyor, sıradaki ve GitHub taranırken çekilecek bilinmez", () => {
    const { rows } = buildRows({ repos: [repo({ behind: 2 })], unconfigured: [] }, [app({ active: true })]);
    const row = rows[0]!;
    expect(rowLights(row, ctx()).coolify).toBe("run");
    expect(rowLights(row, ctx()).push).toBe("pull");
    expect(rowLights(row, ctx({ remotePending: true })).push).toBe("unknown");
    const idle = buildRows({ repos: [repo()], unconfigured: [] }, [app()]).rows[0]!;
    expect(rowLights(idle, ctx({ queued: new Set([1]) })).coolify).toBe("wait");
  });
});
