// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Faz 83: Kurulum > hosting: tür seçimi, panel bağlama (anahtar yalnız gönderilir), alan adlarını listeleme ve projeye ekleme. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import { AuthGate } from "@/features/auth/AuthGate";
import { tr } from "@/i18n/tr";
import { HostingStep } from "./HostingStep";

const s = tr.setup.hosting;
const SECRET = "gizli-anahtar-0123456789";

function mockApi() {
  const calls: { url: URL; init?: RequestInit }[] = [];
  let connections: object[] = [];
  const conn = { name: "Reseller", kind: "whm", kind_label: "WHM (reseller hosting)", base_url: "https://panel.ornek.com:2087",
    user: "root", usable: true, created_at: "2026-11-26T10:00:00Z" };
  const fn = vi.fn(async (input: string, init?: RequestInit) => {
    const url = new URL(String(input), "http://pcc.test");
    calls.push({ url, init });
    const json = (body: unknown, code = 200) => new Response(JSON.stringify(body), { status: code, headers: { "Content-Type": "application/json" } });
    const p = url.pathname;
    if (p === "/api/auth/status") return json({ mode: "desktop", version: "0.8.0", login_required: false, setup_done: true });
    if (p === "/api/hosting/test") return json({ ok: true, version: null, domain_count: 2 });
    if (p === "/api/hosting" && init?.method === "POST") {
      connections = [conn];
      return json(conn, 201);
    }
    if (p === "/api/hosting") return json(connections);
    if (p === "/api/hosting/Reseller/domains")
      return json({ name: "Reseller", version: null, domains: [
        { domain: "ornek.com", owner: "ornek", project: { id: 1, name: "Örnek" } },
        { domain: "yeni-site.com", owner: "yeni", project: null }] });
    if (p === "/api/hosting/Reseller/add-project") return json({ project_id: 9, name: "Yeni Site", job_id: 3, crawl_started: true }, 201);
    return json({ detail: "yok" }, 404);
  });
  vi.stubGlobal("fetch", fn);
  return calls;
}

function renderStep() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <CoreProvider>
        <AuthGate>
          <MemoryRouter>
            <HostingStep />
          </MemoryRouter>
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

describe("Hosting bağlantısı", () => {
  it("tür listesi Coolify ve panelleri içerir; paylaşımlı hosting uyarısı görünür", async () => {
    mockApi();
    renderStep();
    const select = (await screen.findByLabelText(s.typeLabel)) as HTMLSelectElement;
    expect([...select.options].map((o) => o.textContent)).toEqual(Object.values(s.kinds));
    expect(screen.getByText(s.shared)).toBeTruthy();
  });

  it("WHM: formu doldur, dene, bağla; alan adlarını göster ve olmayanı projeye ekle", async () => {
    const calls = mockApi();
    renderStep();
    fireEvent.change(await screen.findByLabelText(s.typeLabel), { target: { value: "whm" } });
    expect(screen.getByText(s.howTo.whm)).toBeTruthy();
    fireEvent.change(screen.getByLabelText(s.name), { target: { value: "Reseller" } });
    fireEvent.change(screen.getByLabelText(new RegExp(`^${s.url}`)), { target: { value: "panel.ornek.com" } });
    fireEvent.change(screen.getByLabelText(s.user), { target: { value: "root" } });
    fireEvent.change(screen.getByLabelText(s.token.whm), { target: { value: SECRET } });
    fireEvent.click(screen.getByRole("button", { name: s.test }));
    expect(await screen.findByText(s.testOk(2, null))).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: s.connect }));
    const post = await waitFor(() => {
      const c = calls.find((x) => x.url.pathname === "/api/hosting" && x.init?.method === "POST");
      if (!c) throw new Error("bekleniyor");
      return c;
    });
    expect(JSON.parse(String(post.init?.body))).toEqual({ kind: "whm", base_url: "panel.ornek.com", user: "root", token: SECRET, name: "Reseller" });
    // Anahtar yalnız ekleme/deneme isteğinde gider; kayıt sonrası ekranda ve listede görünmez.
    expect(await screen.findByText("WHM (reseller hosting) · https://panel.ornek.com:2087")).toBeTruthy();
    expect(document.body.textContent).not.toContain(SECRET);
    fireEvent.click(screen.getByRole("button", { name: s.domains }));
    expect(await screen.findByText("yeni-site.com")).toBeTruthy();
    expect(screen.getByText(s.inProject("Örnek"))).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: s.addProject }));
    expect(await screen.findByText(s.added("Yeni Site"))).toBeTruthy();
    const added = calls.find((x) => x.url.pathname === "/api/hosting/Reseller/add-project")!;
    expect(JSON.parse(String(added.init?.body))).toEqual({ domain: "yeni-site.com" });
  });

  it("Plesk: kullanıcı adı alanı yoktur", async () => {
    mockApi();
    renderStep();
    fireEvent.change(await screen.findByLabelText(s.typeLabel), { target: { value: "plesk" } });
    expect(screen.queryByLabelText(s.user)).toBeNull();
    expect(screen.getByLabelText(s.token.plesk)).toBeTruthy();
  });
});
