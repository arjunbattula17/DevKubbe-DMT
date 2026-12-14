// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Uygulamalar (Faz 48): ölçülmemiş durum ve indirme "Ölçülmedi"/"—" görünür, asla "Mağazada" ya da 0 değil (kural 6). */
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { AppRelease, AppSummary } from "@/api/types";
import { tr } from "@/i18n/tr";
import { AppStatus, appTone, sumText } from "./shared";

afterEach(cleanup);

const base: AppSummary = {
  id: 1, project_id: 1, project_name: "Proje", platform: "android", store_id: "com.ornek.app", label: null, name: "Örnek",
  enabled: true, account_id: null, account_label: null, remote_id: null, public: null, status: null,
  installs_7d: null, installs_28d: null, visitors_28d: null, reviews: null, sync: null, console: null,
};

const release: AppRelease = {
  id: 5, kind: "version", external_key: "v1", track: "IOS", track_tr: "IOS", version: "1.2", state: "REJECTED",
  state_tr: "Reddedildi", tone: "bad", state_at: null, first_seen_at: "2026-10-20T00:00:00Z",
  last_seen_at: "2026-10-20T00:00:00Z", present: true, user_fraction: null, version_codes: null,
};

describe("AppStatus", () => {
  it("hiç ölçülmemiş uygulama Ölçülmedi gösterir", () => {
    render(<AppStatus app={base} />);
    expect(screen.getByText(tr.apps.notMeasured)).toBeTruthy();
    expect(appTone(base)).toBeNull();
  });

  it("herkese açık sayfa yoksa bulunamadı, resmi durum varsa onu gösterir", () => {
    const missing = { ...base, public: { checked_at: "x", published: false, name: null, version: null, last_updated: null, rating: null, rating_count: null, store_url: null, error: null } };
    render(<AppStatus app={missing} />);
    expect(screen.getByText(tr.apps.notFound)).toBeTruthy();
    cleanup();
    render(<AppStatus app={{ ...missing, status: release }} />);
    expect(screen.getByText("Reddedildi")).toBeTruthy();
    expect(screen.getByText("1.2")).toBeTruthy();
    expect(appTone({ ...base, status: release })).toBe("bad");
  });

  it("ölçülmemiş indirme tire, ölçülmüş 0 sıfır", () => {
    expect(sumText(null)).toBe(tr.common.dash);
    expect(sumText({ total: 0, days_measured: 3 })).toBe("0");
  });
});
