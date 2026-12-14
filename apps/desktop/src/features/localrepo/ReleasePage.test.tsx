// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Commit & Push & Deploy yüklenirken: önce satır iskeleti, sonra bilgisayardaki durum (GitHub taraması sürerken
 * "kısmi" göstergesiyle); proje yoksa boş durum. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import type { LocalRepoRow } from "@/api/types";
import { AuthGate } from "@/features/auth/AuthGate";
import { ReleasePage } from "./ReleasePage";

const repo = (over: Partial<LocalRepoRow> = {}): LocalRepoRow => ({
  project_id: 1, slug: "p", name: "Örnek Seyahat", path: "C:/p", branch: "main", upstream: "origin/main",
  upstream_sha: "abcdef1234", remote_repo: "ornek-kullanici/p", ahead: 0, behind: 0, dirty_count: 0,
  dirty_files: [], pending: false, error: null, fetched: false, fetch_error: null, ...over,
});

type Reply = { body: unknown } | "never";

function stub(routes: (url: URL) => Reply | undefined) {
  vi.stubGlobal("fetch", vi.fn(async (input: string) => {
    const url = new URL(String(input), "http://pcc.test");
    if (url.pathname === "/api/auth/status")
      return Response.json({ mode: "desktop", version: "0.5.0", login_required: false, setup_done: true });
    const r = routes(url);
    if (r === "never") return new Promise<Response>(() => {});
    if (!r) return Response.json({ detail: "yok" }, { status: 404 });
    return Response.json(r.body);
  }));
}

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <CoreProvider>
        <AuthGate>
          <MemoryRouter><ReleasePage /></MemoryRouter>
        </AuthGate>
      </CoreProvider>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  setEndpoint(null);
});

describe("Commit & Push & Deploy: yükleme", () => {
  it("ilk yüklemede satır iskeleti; GitHub taraması sürerken bilgisayardaki durum ve 'kısmi' göstergesi", async () => {
    let quickReady = false;
    stub((url) => {
      if (url.pathname === "/api/localrepo/pending") {
        if (url.searchParams.get("fetch")) return "never";
        return quickReady ? { body: { repos: [repo()], unconfigured: [] } } : "never";
      }
      if (url.pathname === "/api/coolify/overview") return { body: { servers: [], apps: [] } };
      if (url.pathname === "/api/localrepo/queue") return { body: { trains: [] } };
      return undefined;
    });
    renderPage();
    expect(await screen.findByText("Projelerin git durumu okunuyor…")).toBeTruthy();
    cleanup();

    quickReady = true;
    renderPage();
    expect(await screen.findByText("Örnek Seyahat")).toBeTruthy();
    expect(screen.getByText(/GitHub taraması sürüyor/)).toBeTruthy();
    expect(screen.queryByText("Projelerin git durumu okunuyor…")).toBeNull();
  });

  it("yerel klasörü tanımlı proje yoksa boş durum ve ekleme düğmesi", async () => {
    stub((url) => {
      if (url.pathname === "/api/localrepo/pending") return { body: { repos: [], unconfigured: [] } };
      if (url.pathname === "/api/coolify/overview") return { body: { servers: [], apps: [] } };
      if (url.pathname === "/api/localrepo/queue") return { body: { trains: [] } };
      return undefined;
    });
    renderPage();
    expect(await screen.findByText("Yerel klasörü tanımlı proje yok")).toBeTruthy();
    expect(screen.queryByText(/GitHub taraması sürüyor/)).toBeNull();
  });
});
