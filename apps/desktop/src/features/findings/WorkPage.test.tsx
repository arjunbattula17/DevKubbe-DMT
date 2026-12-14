// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Bulgular ve Görevler (Faz 64): özet şeridi (kural 6), sorun kümeleri → tüm bulgular geçişi, kapsam süzgeci ve
 * Blog Merkezi bağlantısı, yinelenen SEO bulguları, görev kaynağı rozeti, sayfa bulgu listesi. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import { AuthGate } from "@/features/auth/AuthGate";
import { tr } from "@/i18n/tr";
import { PageFindingsList } from "./PageFindingsList";
import { WorkPage } from "./WorkPage";

type Handler = (url: URL) => { status: number; body?: unknown } | undefined;

function mockApi(handler: Handler) {
  const fn = vi.fn(async (input: string) => {
    const url = new URL(String(input), "http://pcc.test");
    if (url.pathname === "/api/auth/status")
      return Response.json({ mode: "desktop", version: "0.7.7", login_required: false, setup_done: true });
    const res = handler(url) ?? { status: 404, body: { detail: "yok" } };
    return new Response(res.body === undefined ? "" : JSON.stringify(res.body), { status: res.status, headers: { "Content-Type": "application/json" } });
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

function Where() {
  const loc = useLocation();
  return <span data-testid="where">{`${loc.pathname}${loc.search}`}</span>;
}

function renderAt(path: string, node: ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <CoreProvider>
        <AuthGate>
          <MemoryRouter initialEntries={[path]}>
            <Routes>
              <Route path="*" element={<>{node}<Where /></>} />
            </Routes>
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
});

const SETUP_ON = { active_assignments: 2, quick_setup_available: false, pending: [] };
const SUMMARY = { rules_ran: true, open_total: 12, critical: 1, high: 4, duplicates_hidden: 3, tasks_open: 2, tasks_waiting_approval: 1 };
const CLUSTER = {
  cluster_key: "abc123", project_id: 1, project_name: "Örnek Umre", rule_key: "SEO-002", page_type: "landing", category: "seo",
  severity: "high", risk: "A", count: 7, page_count: 7, max_priority: 40, sample_message: "Meta description eksik", opened_at: "2026-11-01T03:00:00Z",
};
const FINDING = {
  id: 41, fingerprint: "x", project_id: 1, project_name: "Örnek Umre", page_id: 5, page_url: "https://ornek.com/umre-turlari",
  target_key: "page:5", rule_key: "SEO-002", category: "seo", severity: "high", risk: "A", status: "open", status_tr: "AÇIK",
  message_tr: "Meta description eksik", measured: {}, evidence: {}, page_type: "landing", cluster_key: "abc123", priority_score: 40,
  priority: {}, note_tr: null, opened_at: "2026-11-01T03:00:00Z", last_seen_at: "2026-11-05T03:00:00Z", resolved_at: null,
  snoozed_until: null, task_id: null, created_at: "2026-11-01T03:00:00Z", updated_at: "2026-11-05T03:00:00Z",
};
const TASK = {
  id: 9, project_id: 1, project_name: "Örnek Umre", cluster_key: "gsc.reason:1:crawled", title_tr: "GSC: Tarandı, dizinde değil (4 sayfa)",
  description_tr: null, category: "indexing", severity: null, risk: "B", action_channel: "code_change", action_channel_tr: "Kod değişikliği (Claude)",
  status: "new", status_tr: "YENİ", assignee: null, finding_count: 0, approved_at: null, approved_by: null, approval_note_tr: null,
  note_tr: null, created_at: "2026-11-05T08:00:00Z", updated_at: "2026-11-05T08:00:00Z", started_at: null, completed_at: null,
};
const TASK_FROM_FINDING = { ...TASK, id: 10, cluster_key: "abc123", title_tr: "7 bulgu — Meta description eksik", finding_count: 7, source: "finding" };

function baseHandler(extra?: Handler): Handler {
  return (url) => {
    const hit = extra?.(url);
    if (hit) return hit;
    switch (url.pathname) {
      case "/api/strategy-setup": return { status: 200, body: SETUP_ON };
      case "/api/findings/summary": return { status: 200, body: SUMMARY };
      case "/api/findings/clusters": return { status: 200, body: [CLUSTER] };
      case "/api/findings": return { status: 200, body: [FINDING] };
      case "/api/findings/41": return { status: 200, body: { ...FINDING, history: [] } };
      case "/api/projects": return { status: 200, body: [] };
      case "/api/dashboard/queue": return { status: 200, body: { pending_total: 0, projects: [] } };
      case "/api/strategy-catalog": return { status: 200, body: { page_type_keys: { landing: "Açılış sayfası" } } };
      case "/api/readiness": return { status: 200, body: { projects: [{ project_id: 1, categories: { seo: { pass: 3, fail: 1, warn: 0, other: 0 } } }], note_tr: "" } };
      case "/api/tasks/board": return { status: 200, body: { columns: [
        { label: "Yeni", statuses: ["new", "reviewed"], count: 2, tasks: [TASK, TASK_FROM_FINDING] },
        { label: "Planlı", statuses: ["planned", "waiting_approval"], count: 0, tasks: [] },
      ] } };
      case "/api/tasks": return { status: 200, body: [TASK] };
      default: return undefined;
    }
  };
}

describe("Bulgular ve Görevler", () => {
  it("özet şeridi sayıları gösterir; kümeden 'Sayfaları gör' tüm bulgulara küme süzgeciyle geçer", async () => {
    const fetchMock = mockApi(baseHandler());
    renderAt("/bulgular", <WorkPage />);

    expect(await screen.findByText("Meta description eksik")).toBeTruthy();
    expect(screen.getByText("5")).toBeTruthy(); // 1 kritik + 4 yüksek
    expect(screen.getByText(tr.findings.work.cards.criticalHighHint("1", "4", "12"))).toBeTruthy();
    // Varsayılan kapsam site geneli: blog yazıları istenmez.
    const clusterCall = fetchMock.mock.calls.map((c) => String(c[0])).find((u) => u.includes("/api/findings/clusters"));
    expect(clusterCall).toContain("exclude_page_type=blog_article");
    expect(screen.getByText(tr.findings.duplicatesHidden("3"))).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: tr.findings.viewCluster }));
    await waitFor(() => expect(screen.getByTestId("where").textContent).toContain("sekme=bulgular"));
    expect(screen.getByTestId("where").textContent).toContain("kume=abc123");
    expect(await screen.findByText(tr.findings.clusterFilter("SEO-002"))).toBeTruthy();
    const pageLink = await screen.findByRole("link", { name: "/umre-turlari" });
    expect(pageLink.getAttribute("href")).toBe("/sayfalar/5");
    await waitFor(() => expect(fetchMock.mock.calls.some((c) => String(c[0]).includes("cluster_key=abc123"))).toBe(true));

    // Satır → bulgu ayrıntısı; sayfa adresi bağlantıdır.
    fireEvent.click(screen.getByText(tr.findings.columns.message).closest("table")!.querySelector("tbody tr")!);
    const dialogLink = await screen.findByRole("link", { name: "https://ornek.com/umre-turlari" });
    expect(dialogLink.getAttribute("href")).toBe("/sayfalar/5");
    expect(screen.getByRole("button", { name: tr.tasks.createFromFinding })).toBeTruthy();
  });

  it("kural çalışmadıysa bulgu kartı 'Ölçülmedi', strateji yoksa kurulum yönlendirmesi gösterir (kural 6)", async () => {
    mockApi(baseHandler((url) => {
      if (url.pathname === "/api/strategy-setup") return { status: 200, body: { active_assignments: 0, quick_setup_available: true, pending: ["genel-seo"] } };
      if (url.pathname === "/api/findings/summary") return { status: 200, body: { ...SUMMARY, rules_ran: false, open_total: 0, critical: 0, high: 0, duplicates_hidden: 0 } };
      return undefined;
    }));
    renderAt("/bulgular", <WorkPage />);
    expect(await screen.findByText(tr.findings.noStrategy.title)).toBeTruthy();
    expect(screen.getAllByText(tr.common.notMeasured).length).toBeGreaterThanOrEqual(2); // bulgu + kontrol bekleyen
    expect(screen.getAllByText("2").length).toBeGreaterThanOrEqual(1); // açık görev ölçülmüş bir sayıdır
  });

  it("blog kapsamında Blog Merkezi bağlantısı; 'Yinelenenleri göster' isteğe include_duplicates ekler", async () => {
    const fetchMock = mockApi(baseHandler());
    renderAt("/bulgular?kapsam=blog", <WorkPage />);
    const blogLink = await screen.findByRole("link", { name: tr.findings.goBlog });
    expect(blogLink.getAttribute("href")).toBe("/blog");
    await waitFor(() => expect(fetchMock.mock.calls.some((c) => String(c[0]).includes("page_type=blog_article"))).toBe(true));

    fireEvent.click(await screen.findByRole("button", { name: tr.findings.showDuplicates }));
    await waitFor(() => expect(fetchMock.mock.calls.some((c) => String(c[0]).includes("include_duplicates=true"))).toBe(true));
    expect(screen.getByTestId("where").textContent).toContain("yinelenen=1");
  });

  it("görevler sekmesi kaynağı rozetle gösterir; onay bekleyen kartı listeyi o durumla açar", async () => {
    const fetchMock = mockApi(baseHandler());
    renderAt("/bulgular?sekme=gorevler", <WorkPage />);
    const lane = await screen.findByRole("region", { name: "Yeni" });
    expect(within(lane).getByText(String(tr.tasks.source.gsc))).toBeTruthy();
    expect(within(lane).getByText(String(tr.tasks.source.finding))).toBeTruthy();
    expect(screen.getByRole("region", { name: "Planlı" }).textContent).toContain(tr.tasks.emptyColumn);

    fireEvent.click(screen.getByText(tr.findings.work.cards.waitingApproval));
    await waitFor(() => expect(fetchMock.mock.calls.some((c) => String(c[0]).includes("status=waiting_approval"))).toBe(true));
    expect(screen.getByTestId("where").textContent).toContain("durum=waiting_approval");
  });

  it("görev ayrıntısındaki bağlı bulgu tıklanınca bulgu ayrıntısı açılır", async () => {
    mockApi(baseHandler((url) => {
      if (url.pathname === "/api/tasks/10") return { status: 200, body: {
        ...TASK_FROM_FINDING, findings: [{ id: 41, rule_key: "SEO-002", message_tr: "Meta description eksik", severity: "high", status: "in_task" }],
        history: [], claim_active: false, comment_count: 0, code: "PCC-10", commits: [],
      } };
      if (url.pathname === "/api/tasks/10/comments") return { status: 200, body: [] };
      return undefined;
    }));
    renderAt("/bulgular?sekme=gorevler", <WorkPage />);
    fireEvent.click(await screen.findByText(TASK_FROM_FINDING.title_tr));
    fireEvent.click(await screen.findByRole("button", { name: /SEO-002/ }));
    const link = await screen.findByRole("link", { name: FINDING.page_url });
    expect(link.getAttribute("href")).toBe("/sayfalar/5");
  });

  it("boş görev panosu görevlerin GSC 'Sorunu çöz'den de açıldığını söyler", async () => {
    mockApi(baseHandler((url) => (url.pathname === "/api/tasks/board"
      ? { status: 200, body: { columns: [{ label: "Yeni", statuses: ["new"], count: 0, tasks: [] }] } } : undefined)));
    renderAt("/bulgular?sekme=gorevler", <WorkPage />);
    expect(await screen.findByText(tr.tasks.emptyHint)).toBeTruthy();
    expect(tr.tasks.emptyHint).toContain("Sorunu çöz");
  });
});

describe("Sayfa bulgu listesi", () => {
  it("sayfanın bulgularını listeler ve sayfa ayrıntısına bağlanır", async () => {
    const fetchMock = mockApi((url) => {
      if (url.pathname === "/api/findings") return { status: 200, body: [FINDING] };
      if (url.pathname === "/api/pages/5/intelligence") return { status: 200, body: { page: { id: 5, url: FINDING.page_url, page_type: "landing", state: "ok" }, categories: {}, reasons: [], findings: [], not_checked: false, outdated: false, note_tr: "" } };
      return undefined;
    });
    renderAt("/blog", <PageFindingsList pageId={5} />);
    expect(await screen.findByText("Meta description eksik")).toBeTruthy();
    expect(fetchMock.mock.calls.some((c) => String(c[0]).includes("page_id=5"))).toBe(true);
    expect(screen.getByRole("link", { name: tr.findings.pageList.openAll }).getAttribute("href")).toBe("/sayfalar/5");
  });

  it("hiç kontrol edilmemiş sayfada 'sorun yok' demez (kural 6)", async () => {
    mockApi((url) => {
      if (url.pathname === "/api/findings") return { status: 200, body: [] };
      if (url.pathname === "/api/pages/6/intelligence") return { status: 200, body: { page: { id: 6, url: "https://ornek.com/x", page_type: null, state: "ok" }, categories: {}, reasons: [], findings: [], not_checked: true, outdated: false, note_tr: "" } };
      return undefined;
    });
    renderAt("/blog", <PageFindingsList pageId={6} />);
    expect(await screen.findByText(tr.findings.pageList.notChecked)).toBeTruthy();
    expect(screen.queryByText(tr.findings.pageList.empty)).toBeNull();
  });
});
