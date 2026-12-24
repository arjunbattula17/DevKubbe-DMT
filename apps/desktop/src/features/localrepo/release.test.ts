// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { describe, expect, it } from "vitest";
import type { CoolifyApp, CoolifyDeployment, LocalRepoRow } from "@/api/types";
import { appDrift, appProblem, buildRows, matches, problemCount, pushWaiting, stuckMinutes } from "./release";

const repo = (over: Partial<LocalRepoRow> = {}): LocalRepoRow => ({
  project_id: 1, slug: "p", name: "Proje", path: "C:/p", branch: "main", upstream: "origin/main",
  upstream_sha: "abcdef1234", remote_repo: "ornek-kullanici/p", ahead: 0, behind: 0, dirty_count: 0,
  dirty_files: [], pending: false, error: null, fetched: true, fetch_error: null, ...over,
});

const dep = (status: string, sha = "abcdef1"): CoolifyDeployment => ({
  deployment_uuid: `${status}-${sha}`, status, commit_sha: sha, commit_message: "m", created_at: "2026-10-15T10:00:00Z",
  finished_at: null, log_tail: null, url: null,
});

const app = (over: Partial<CoolifyApp> = {}): CoolifyApp => {
  const deployments = over.deployments ?? [dep("finished")];
  return {
    id: 1, server_id: 1, server_name: "H1", uuid: "u", name: "p:main", short_name: "p:main", fqdn: null,
    git_repository: "ornek-kullanici/p", repo: "ornek-kullanici/p", git_branch: "main", status: "running:healthy", bad: false,
    project_id: 1, project_name: "Proje", match_reason: null, url: "", active: false,
    latest: deployments[0] ?? null, ...over, deployments,
  };
};

describe("Yayın Merkezi", () => {
  it("menü rozeti yalnız hatasız ve bekleyen depoları sayar; ölçülmediyse sıfırdır", () => {
    const local = { unconfigured: [], repos: [
      repo({ project_id: 1, pending: true, ahead: 2 }),
      repo({ project_id: 2, pending: true, dirty_count: 3 }),
      repo({ project_id: 3, pending: true, ahead: 1, error: "erişilemedi" }),
      repo({ project_id: 4 }),
    ] };
    expect(pushWaiting(local)).toEqual({ projects: 2, commits: 2, dirty: 1 });
    expect(pushWaiting(undefined)).toEqual({ projects: 0, commits: 0, dirty: 0 });
  });

  it("30 dakikadan uzun süren deploy takılmış sayılır ve sorun olur", () => {
    const now = Date.parse("2026-11-23T17:00:00Z");
    const d = (status: string, at: string) => ({ ...dep(status), created_at: at });
    expect(stuckMinutes(d("in_progress", "2026-11-23T16:45:00Z"), now)).toBeNull();
    expect(stuckMinutes(d("in_progress", "2026-11-23T13:35:00Z"), now)).toBe(205);
    expect(stuckMinutes(d("queued", "2026-11-23T16:00:00Z"), now)).toBe(60);
    expect(stuckMinutes(d("finished", "2026-11-23T13:35:00Z"), now)).toBeNull();
    expect(stuckMinutes({ ...dep("in_progress"), created_at: null }, now)).toBeNull();
    // Test verisinin deploy tarihi eski: sürmekte olan deploy takılmış görünür.
    expect(appProblem(app({ active: true, deployments: [dep("in_progress")] }))).toBe(true);
    expect(appProblem(app())).toBe(false);
  });

  it("push canlıdaysa uyumlu, değilse uyarır", () => {
    expect(appDrift(app(), repo())).toEqual([]);
    expect(appDrift(app({ deployments: [dep("finished", "1111111")] }), repo())[0]).toContain("henüz deploy edilmedi");
    expect(appDrift(app({ active: true, deployments: [dep("in_progress", "1111111")] }), repo())).toEqual([]);
  });

  it("farklı depo ya da dal deploy ediliyorsa uyarır", () => {
    expect(appDrift(app({ repo: "omeraktas1/p", deployments: [dep("finished", "1111111")] }), repo())[0]).toContain("omeraktas1/p");
    // Farklı ad ama aynı commit canlıda: taşınmış/yönlendirilen depo, uyarı yok.
    expect(appDrift(app({ repo: "omeraktas1/p" }), repo())).toEqual([]);
    expect(appDrift(app({ git_branch: "master" }), repo())[0]).toContain("master");
  });

  it("başarısız deploy en üste, kapalı ama hiç deploy edilmemiş uygulama yalnız uyarı", () => {
    const local = {
      repos: [repo(), repo({ project_id: 2, name: "Bozuk" }), repo({ project_id: 3, name: "Eski", pending: true, dirty_count: 1 })],
      unconfigured: [{ project_id: 4, name: "Klasörsüz" }, { project_id: 5, name: "Yalnız Coolify" }],
    };
    const apps = [
      app(),
      app({ id: 2, project_id: 2, deployments: [dep("failed")] }),
      app({ id: 3, project_id: 3, bad: true, status: "exited:unhealthy", deployments: [] }),
      app({ id: 5, project_id: 5 }),
    ];
    const { rows, noPath } = buildRows(local, apps);
    expect(rows.map((x) => [x.name, x.level])).toEqual([
      ["Bozuk", "bad"], ["Eski", "warn"], ["Proje", "ok"], ["Yalnız Coolify", "ok"],
    ]);
    expect(noPath.map((x) => x.name)).toEqual(["Klasörsüz"]);
    expect(rows.filter((x) => matches(x, "push")).map((x) => x.name)).toEqual(["Eski"]);
    expect(problemCount(apps)).toBe(1);
  });
});
