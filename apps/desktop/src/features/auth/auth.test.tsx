// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, requestInit, setEndpoint, setUnauthorizedHandler } from "@/api/client";
import { CoreProvider } from "@/api/core";
import { generatePassword } from "@/features/account/UsersPage";
import { describeUserAgent } from "@/lib/useragent";
import { AuthGate, svgDataUri } from "./AuthGate";

type Handler = (url: string, init: RequestInit) => { status: number; body?: unknown };

function mockFetch(handler: Handler) {
  const fn = vi.fn(async (url: string, init: RequestInit = {}) => {
    const { status, body } = handler(String(url), init);
    return new Response(body === undefined ? "" : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

const ME = {
  id: 1, username: "murat", display_name: null, role: "admin", role_tr: "Yönetici", totp_enabled: true,
  must_change_password: false, disabled_at: null, created_at: "2026-10-01T00:00:00Z", last_login_at: null,
  active_sessions: 1, session_id: 5, session_kind: "browser", scope: "full", recovery_codes_left: 10,
};
const SERVER_STATUS = { mode: "server", version: "0.4.0", login_required: true, setup_done: true };

function renderGate() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <CoreProvider>
        <AuthGate>
          <div>{"Uygulama içeriği"}</div>
        </AuthGate>
      </CoreProvider>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  setEndpoint(null);
  setUnauthorizedHandler(null);
});

describe("API istemcisi: belirteç ve çerez kipleri", () => {
  it("belirteçli bağlantı Authorization gönderir, çerez göndermez", () => {
    const init = requestInit({ baseUrl: "http://127.0.0.1:5000", token: "abc", kind: "local" }, { method: "POST", body: { a: 1 } });
    const headers = init.headers as Record<string, string>;
    expect(headers.Authorization).toBe("Bearer abc");
    expect(headers["X-PCC-Request"]).toBeUndefined();
    expect(init.credentials).toBe("omit");
    expect(headers["Content-Type"]).toBe("application/json");
  });
  it("çerezli bağlantı CSRF başlığı gönderir, Authorization göndermez", () => {
    const init = requestInit({ baseUrl: "", token: null, kind: "web" });
    const headers = init.headers as Record<string, string>;
    expect(headers.Authorization).toBeUndefined();
    expect(headers["X-PCC-Request"]).toBe("1");
    expect(init.credentials).toBe("same-origin");
  });
  it("sunucuda 401 giriş ekranına döndürür; yerel çekirdekte ve giriş denemesinde döndürmez", async () => {
    mockFetch(() => ({ status: 401, body: { detail: "Oturum açmanız gerekiyor" } }));
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    setEndpoint({ baseUrl: "", token: null, kind: "web" });
    await expect(api("/api/projects")).rejects.toMatchObject({ status: 401, message: "Oturum açmanız gerekiyor" });
    expect(handler).toHaveBeenCalledTimes(1);
    await expect(api("/api/auth/login", { method: "POST", body: {} })).rejects.toBeInstanceOf(ApiError);
    expect(handler).toHaveBeenCalledTimes(1);
    setEndpoint({ baseUrl: "http://127.0.0.1:5000", token: "t", kind: "local" });
    await expect(api("/api/projects")).rejects.toBeInstanceOf(ApiError);
    expect(handler).toHaveBeenCalledTimes(1);
  });
  it("429 yanıtı Türkçe hata verir", async () => {
    mockFetch(() => ({ status: 429 }));
    setEndpoint({ baseUrl: "", token: null, kind: "web" });
    await expect(api("/api/auth/login")).rejects.toMatchObject({ status: 429, message: "Çok fazla deneme yapıldı; bir süre sonra tekrar deneyin." });
  });
});

describe("giriş kapısı", () => {
  it("yerel çekirdekte (giriş gerekmez) içeriği doğrudan gösterir", async () => {
    mockFetch((url) => (url.endsWith("/api/auth/status") ? { status: 200, body: { ...SERVER_STATUS, mode: "desktop", login_required: false } } : { status: 404 }));
    renderGate();
    expect(await screen.findByText("Uygulama içeriği")).toBeTruthy();
  });

  it("oturum yoksa giriş formu, sonra 2FA kodu adımı", async () => {
    let loggedIn = false;
    const fetchMock = mockFetch((url, init) => {
      if (url.endsWith("/api/auth/status")) return { status: 200, body: SERVER_STATUS };
      if (url.endsWith("/api/auth/me")) return loggedIn ? { status: 200, body: ME } : { status: 401, body: { detail: "Oturum açmanız gerekiyor" } };
      if (url.endsWith("/api/auth/login")) return { status: 200, body: { stage: "totp", challenge: "ch-0123456789" } };
      if (url.endsWith("/api/auth/login/totp")) {
        const body = JSON.parse(String(init.body)) as { code: string; challenge: string; client: string };
        expect(body).toEqual({ challenge: "ch-0123456789", code: "123456", client: "browser" });
        loggedIn = true;
        return { status: 200, body: { stage: "done", session_id: 5, scope: "full", kind: "browser", expires_at: "x" } };
      }
      return { status: 404 };
    });
    renderGate();
    fireEvent.change(await screen.findByLabelText("Kullanıcı adı"), { target: { value: "murat" } });
    fireEvent.change(screen.getByLabelText("Parola"), { target: { value: "Uzun-ve-Guclu-Parola" } });
    fireEvent.click(screen.getByRole("button", { name: "Giriş yap" }));
    const code = await screen.findByLabelText("Doğrulama kodu ya da kurtarma kodu");
    const loginCall = fetchMock.mock.calls.find(([u]) => String(u).endsWith("/api/auth/login"));
    expect((loginCall?.[1]?.headers as Record<string, string>)["X-PCC-Request"]).toBe("1");
    fireEvent.change(code, { target: { value: "123456" } });
    fireEvent.click(screen.getByRole("button", { name: "Doğrula" }));
    expect(await screen.findByText("Uygulama içeriği")).toBeTruthy();
  });

  it("kullanıcı yoksa ilk yönetici komutunu gösterir", async () => {
    mockFetch((url) =>
      url.endsWith("/api/auth/status") ? { status: 200, body: { ...SERVER_STATUS, setup_done: false } } : { status: 401, body: { detail: "x" } },
    );
    renderGate();
    expect(await screen.findByText("pcc-core user add <ad> --role admin")).toBeTruthy();
  });

  it("2FA kurulmamış oturum kurulum ekranına, geçici parolalı oturum parola ekranına gider", async () => {
    let me: Record<string, unknown> = { ...ME, scope: "enroll", totp_enabled: false };
    mockFetch((url) => {
      if (url.endsWith("/api/auth/status")) return { status: 200, body: SERVER_STATUS };
      if (url.endsWith("/api/auth/me")) return { status: 200, body: me };
      return { status: 404 };
    });
    const view = renderGate();
    expect(await screen.findByText("İki adımlı doğrulamayı (2FA) kurun")).toBeTruthy();
    expect(screen.queryByText("Uygulama içeriği")).toBeNull();
    view.unmount();
    me = { ...ME, must_change_password: true };
    renderGate();
    expect(await screen.findByText("Parolanızı değiştirin")).toBeTruthy();
    expect(screen.queryByText("Uygulama içeriği")).toBeNull();
  });

  it("sunucuya ulaşılamazsa bekleme animasyonu, 'bağlanılıyor' ve tekrar deneme", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("ağ yok"))));
    renderGate();
    await waitFor(() => expect(screen.getByRole("button", { name: "Tekrar dene" })).toBeTruthy(), { timeout: 5000 });
    expect(screen.getByText("Sunucuya bağlanılıyor…")).toBeTruthy();
    expect(screen.getByText("Birkaç saniyede bir kendiliğinden yeniden deneniyor.")).toBeTruthy();
    expect(screen.queryByText("Sunucuya ulaşılamadı")).toBeNull();
  });
});

describe("yardımcılar", () => {
  it("üretilen geçici parola politikayı karşılar", () => {
    for (let i = 0; i < 20; i++) {
      const p = generatePassword();
      expect(p).toMatch(/^[A-Za-z2-9]{4}(-[A-Za-z2-9]{4}){3}$/);
      expect(new Set(p).size).toBeGreaterThanOrEqual(6);
    }
  });
  it("QR kodu img için veri adresine dönüşür (betik çalıştırılamaz)", () => {
    const uri = svgDataUri('<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>');
    expect(uri.startsWith("data:image/svg+xml;charset=utf-8,")).toBe(true);
    expect(uri).not.toContain("<script>");
  });
  it("tarayıcı kimliği kısa ada döner", () => {
    expect(describeUserAgent("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36 Edg/140.0")).toBe(
      "Edge · Windows",
    );
    expect(describeUserAgent("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605 Version/18.0 Mobile Safari/604.1")).toBe("Safari · iOS");
    expect(describeUserAgent(null)).toBeNull();
  });
});
