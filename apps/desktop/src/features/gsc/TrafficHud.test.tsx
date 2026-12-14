// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Trafik akışı: şerit yalnız tıklaması olan yolda çizilir (sıfır tıklamalı site akmaz); parçacıklar yalnız tam
 * harekette; site düğümü site ayrıntısını açar. */
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { TrafficOverview } from "@/api/types";
import { agg, trafficOverview, trafficSite } from "./testData";
import { SiteLights, TrafficFlow } from "./TrafficHud";

type Data = Extract<TrafficOverview, { empty: false }>;

afterEach(cleanup);

const ALFA = trafficSite(1, "Alfa", { current: agg(300, 6000) });
const SIFIR = trafficSite(2, "Sıfır", { current: agg(0, 500), previous: agg(0, 400) });
const DATA = trafficOverview([ALFA, SIFIR]) as Data;

describe("TrafficFlow", () => {
  it("motor ve site düğümleri sayılarıyla; sıfır tıklamalı siteye şerit çizilmez", () => {
    const { container } = render(<TrafficFlow data={DATA} reduced={false} onOpenSite={() => {}} />);
    expect(screen.getByText("Google · 420")).toBeTruthy();
    expect(screen.getByText("Alfa · 300")).toBeTruthy();
    expect(screen.getByText("Sıfır · 0")).toBeTruthy();
    const zero = container.querySelector('.trf-site[data-zero="true"]');
    expect(zero?.querySelector(".trf-ribbon")).toBeNull();
    expect(zero?.querySelector("animateMotion")).toBeNull();
    expect(container.querySelector('.trf-site[data-zero="false"] .trf-ribbon')).not.toBeNull();
    expect(container.querySelectorAll("animateMotion").length).toBeGreaterThan(0);
  });

  it("azaltılmış harekette parçacık yok; site düğümü ayrıntıyı açar", () => {
    const open = vi.fn();
    const { container } = render(<TrafficFlow data={DATA} reduced onOpenSite={open} />);
    expect(container.querySelectorAll("animateMotion")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Alfa ayrıntısını aç" }));
    expect(open).toHaveBeenCalledWith(1);
  });

  it("site ışıkları: acil önce, her site bir ışık", () => {
    const bad = trafficSite(3, "Kötü", { warnings: [{ level: "critical", code: "x", engine: "google", text: "düştü" }] });
    const { container } = render(<SiteLights sites={[ALFA, bad]} />);
    expect([...container.querySelectorAll("i")].map((i) => i.dataset.tone)).toEqual(["bad", "ok"]);
  });
});
