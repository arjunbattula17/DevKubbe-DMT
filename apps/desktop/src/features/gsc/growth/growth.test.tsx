// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Faz 80: Trafik > Büyüme Deneyleri — sekme adreste, proje seçilince adaylar; tahmin "tahmin" diye, ölçülmemiş ek tık
 * "—"; inceleme bekleyen deneyde Onayla doğru uca gider; Reddet onay penceresi ister. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import type { GrowthCandidates, GrowthExperiment, GrowthOverview, GrowthSettings } from "@/api/types";
import { AuthGate } from "@/features/auth/AuthGate";
import { trafficOverview, trafficSite } from "../testData";
import { TrafficPage } from "../TrafficPage";

const OVERVIEW: GrowthOverview = {
  counts: {
    hazirlaniyor: 0, inceleme: 1, push_bekliyor: 0, olculuyor: 0, izleniyor: 0, geri_alma_hazir: 0, toparlanma: 0,
    kapandi: 0, reddedildi: 0, iptal: 0,
  },
  active: 1,
  waiting_user: 1,
  decided: 0,
  measured_extra_clicks: null,
  learning: [
    { action: "snippet", counts: { kazandi: 0, notr: 0, zararli: 0, yetersiz: 0, karisik: 0 }, decided: 0, win_rate: null,
      harm_rate: null, avg_extra_clicks: null, win_prob: 0.5, autopilot_blocked: false },
    { action: "content", counts: { kazandi: 0, notr: 0, zararli: 0, yetersiz: 0, karisik: 0 }, decided: 0, win_rate: null,
      harm_rate: null, avg_extra_clicks: null, win_prob: 0.5, autopilot_blocked: false },
  ],
};

const CANDIDATES: GrowthCandidates = {
  period: { start: "2026-10-01", end: "2026-10-29" },
  skipped: { not_blog: 12, low_data: 30 },
  candidates: [{
    page_key: "/blog/hacerul-esved", page_url: "https://www.ornek.test/blog/hacerul-esved", post_slug: "hacerul-esved",
    post_title: "Hacerülesved", source_file: "web/blogs/hacerul-esved.md", action: "snippet", clicks: 2,
    impressions: 576, position: 1.5, ctr: 0.0035, expected_ctr: 0.15, expected_clicks: 67.1, win_prob: 0.5,
    score: 33.5, live_title: "Hacerülesved", live_description: null, opportunity_count: 2, autopilot_blocked: false,
    queries: [{ query: "hacerül esved", clicks: 2, impressions: 500, position: 1.5, ctr: 0.004 }],
  }],
};

const EXP: GrowthExperiment = {
  id: 7, project_id: 1, project_name: "Alfa", page_url: "https://www.ornek.test/blog/kabe", post_slug: "kabe",
  source_file: "web/blogs/kabe.md", action: "content", action_tr: "İçerik güçlendirme", origin: "otomatik",
  state: "inceleme", state_tr: "İnceleme bekliyor", verdict: null, verdict_label_tr: null, verdict_tr: null,
  expected_clicks: 40, win_prob: 0.5, extra_clicks: null, relative_pct: null, warning_tr: null, note_tr: null,
  anchor_date: null, revert_anchor: null, revert_reason_tr: null, created_at: "2026-11-23T08:45:00Z",
  updated_at: "2026-11-23T09:00:00Z", measure: [], confounders: [], recovery: [], evidence: {},
};

// Koruma nedeniyle reddedilmiş deney: nedeni durum rozetinin altında görünür.
const REJECTED: GrowthExperiment = {
  ...EXP, id: 8, post_slug: "mina", state: "reddedildi", state_tr: "Reddedildi",
  note_tr: "Koruma: Hac dönemine bağlı yazı",
};

const SETTINGS: GrowthSettings = { project_id: 1, autopilot: false, max_active: 3, actions: ["snippet", "content"],
  updated_by: null, updated_at: null };

function mockApi() {
  const calls: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (input: string, init?: RequestInit) => {
    const url = new URL(String(input), "http://pcc.test");
    if (url.pathname === "/api/auth/status")
      return Response.json({ mode: "desktop", version: "0.5.0", login_required: false, setup_done: true });
    calls.push(`${init?.method ?? "GET"} ${url.pathname}${url.search}`);
    const routes: Record<string, unknown> = {
      "/api/gsc/panel": trafficOverview([trafficSite(1, "Alfa")]),
      "/api/gsc/events": [],
      "/api/projects": [{ id: 1, name: "Alfa", slug: "alfa" }],
      "/api/growth/overview": OVERVIEW,
      "/api/growth/experiments": [EXP, REJECTED],
      "/api/projects/1/growth/candidates": CANDIDATES,
      "/api/projects/1/growth/settings": SETTINGS,
      "/api/growth/experiments/7/approve": { ...EXP, state: "push_bekliyor" },
      "/api/growth/experiments/7/reject": { ...EXP, state: "reddedildi" },
      "/api/growth/settings": [
        { project_id: 1, name: "Alfa", autopilot: false, max_active: 3, actions: ["snippet", "content"], active: 1,
          published_posts: 40, posts_with_file: 40, eligible: true, reason_tr: null },
        { project_id: 2, name: "Beta", autopilot: false, max_active: 3, actions: ["snippet", "content"], active: 0,
          published_posts: 0, posts_with_file: 0, eligible: false, reason_tr: "Search Console mülkü bağlı değil" },
      ],
      "/api/growth/settings/bulk": [],
    };
    const body = routes[url.pathname];
    return body === undefined ? Response.json({ detail: "yok" }, { status: 404 }) : Response.json(body);
  }));
  return calls;
}

function renderTab() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <CoreProvider>
        <AuthGate>
          <MemoryRouter initialEntries={["/trafik?sekme=buyume"]}>
            <TrafficPage />
          </MemoryRouter>
        </AuthGate>
      </CoreProvider>
    </QueryClientProvider>,
  );
}

beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function showModal(this: HTMLDialogElement) {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function close(this: HTMLDialogElement) {
    this.open = false;
  };
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  setEndpoint(null);
  window.localStorage.clear();
});

describe("Büyüme Deneyleri", () => {
  it("proje seçilmeden adaylar istenmez; ölçülmemiş ek tık — görünür", async () => {
    const calls = mockApi();
    renderTab();
    expect(await screen.findByText("Fırsatları görmek için bir proje seçin.")).toBeTruthy();
    expect(await screen.findByText("kabe")).toBeTruthy();
    expect(calls.some((c) => c.includes("/growth/candidates"))).toBe(false);
    const gained = screen.getByText("Ölçülmüş ek tık").closest("div")?.parentElement;
    expect(gained && within(gained).getAllByText("—").length).toBeGreaterThan(0);
  });

  it("proje seçilince adaylar tahmin olarak listelenir ve Onayla doğru uca gider", async () => {
    window.localStorage.setItem("pcc.buyume.proje", "1");
    const calls = mockApi();
    renderTab();
    expect(await screen.findByText("Hacerülesved")).toBeTruthy();
    expect(screen.getByText("+67 / 28 gün")).toBeTruthy();
    expect(screen.getByText("Beklenen ek tık (tahmin)")).toBeTruthy();
    expect(screen.getByText(/Aday olmayan sayfalar: blog yazısı değil 12 · veri az 30/)).toBeTruthy();
    // Dönem bitişi dışlayıcı (2026-10-29): ekranda son gün 28 Ekim yazılır.
    expect(screen.getByText("Dönem: 01.10.2026 – 28.10.2026")).toBeTruthy();
    expect(screen.getByText("Koruma: Hac dönemine bağlı yazı")).toBeTruthy();
    fireEvent.click(await screen.findByRole("button", { name: "Onayla" }));
    await waitFor(() => expect(calls).toContain("POST /api/growth/experiments/7/approve"));
  });

  it("altta tüm projeler listelenir; Hepsini aç toplu uca gider", async () => {
    const calls = mockApi();
    renderTab();
    expect(await screen.findByText("Otomatik pilot — tüm projeler")).toBeTruthy();
    expect(await screen.findByText("Search Console mülkü bağlı değil")).toBeTruthy();
    expect(screen.getByText("0 / 2 projede açık")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Hepsini aç" }));
    await waitFor(() => expect(calls).toContain("POST /api/growth/settings/bulk"));
  });

  it("Reddet onay penceresi ister", async () => {
    const calls = mockApi();
    renderTab();
    fireEvent.click(await screen.findByRole("button", { name: "Reddet" }));
    expect(calls).not.toContain("POST /api/growth/experiments/7/reject");
    expect(await screen.findByText(/çalışma kopyasından geri alınacak/)).toBeTruthy();
    const dialog = screen.getByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Reddet" }));
    await waitFor(() => expect(calls).toContain("POST /api/growth/experiments/7/reject"));
  });
});
