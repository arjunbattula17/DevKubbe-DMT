// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** "İlk adımlarınız": adım yalnız ölçülünce biter, ölçülemeyen bitmiş sayılmaz, amaç adımları belirler. */
import { describe, expect, it } from "vitest";
import type { SetupAnalysis } from "@/api/types";
import { allDone, type FirstStepInputs, firstSteps, nextFirstStep, setupState, stepKeys } from "./firstSteps";
import type { Source } from "./requirements";

const ok = <T,>(data: T): Source<T> => ({ state: "ok", data });
const setup = (analysis: SetupAnalysis | null, rules = 0) =>
  ok({
    projects: analysis === null ? [] : [{ id: 1, name: "Örnek", domain: analysis === "no_domain" ? null : "ornek.com", repo: false, analysis,
      pages: 0, open_findings: 0, last_crawl_at: null }],
    rules: { active_assignments: rules, quick_setup_available: true, pending: [] },
    tools: {},
  });
const project = ok([{ id: 1, name: "Örnek", primary_domain: "ornek.com" }]) as unknown as FirstStepInputs["projects"];
const indexing = (connected: boolean, sites: object[] = []) =>
  ok({ google: { connected, email: "kisi@ornek.com" }, chrome: { login: null }, sites }) as unknown as FirstStepInputs["indexing"];
const inputs = (over: Partial<FirstStepInputs> = {}): FirstStepInputs => ({
  projects: ok([]), setup: setup(null), indexing: indexing(false), apps: ok([]), storeAccounts: ok([]), ...over,
});
const complete = inputs({ projects: project, setup: setup("done", 1), indexing: indexing(true, [{ engine: "google", project_id: 1 }]) });
const states = (i: FirstStepInputs) => Object.fromEntries(firstSteps([], i).map((s) => [s.key, s.state]));

describe("ilk adımlar", () => {
  it("amaca göre: site dört adım, yalnız mobil yalnız mağaza, çoklu seçim birleşir", () => {
    const site = ["project", "crawl", "search", "rules"];
    for (const p of [[], ["site"], ["blog"], ["hepsi"]] as const) expect(stepKeys(p)).toEqual(site);
    expect(stepKeys(["mobil"])).toEqual(["store"]);
    expect(stepKeys(["gelistirme"])).toEqual(["project", "crawl", "rules"]);
    expect(stepKeys(["mobil", "blog"])).toEqual([...site, "store"]);
  });

  it("boş kurulum: proje sıradaki; tarama ve kural projeyi bekler, Search Console beklemez", () => {
    const steps = firstSteps([], inputs());
    expect(steps.map((s) => [s.key, s.state, s.blocked])).toEqual([
      ["project", "missing", false], ["crawl", "missing", true], ["search", "missing", false], ["rules", "missing", true],
    ]);
    expect(nextFirstStep(steps)?.key).toBe("project");
  });

  it("taranan sitede tarama adımı tamam değil, sıradaki de değil; adressiz proje site adresine götürür", () => {
    const running = firstSteps([], inputs({ projects: project, setup: setup("running") }));
    expect(running[1]).toMatchObject({ state: "collecting", project: { id: 1 } });
    expect(nextFirstStep(running)?.key).toBe("search");
    expect(firstSteps([], inputs({ projects: project, setup: setup("no_domain") }))[1]).toMatchObject({ target: "domain", blocked: false });
  });

  it("Search Console: hesap bağlı ama eşleşen site yoksa tamam değildir, nedeni yazar", () => {
    const step = firstSteps([], inputs({ indexing: indexing(true) }))[2]!;
    expect(step.state).toBe("missing");
    expect(step.detail).toBeTruthy();
  });

  it("ölçülemeyen ya da okunamayan adım tamam sayılmaz", () => {
    const none = { state: "unavailable" } as const;
    expect(states(inputs({ projects: project, setup: none, indexing: none }))).toEqual({ project: "ok", crawl: "unknown", search: "unknown", rules: "unknown" });
    expect(states(inputs({ projects: project, setup: { state: "error" } })).crawl).toBe("error");
    expect(allDone(firstSteps([], inputs({ projects: project, setup: none, indexing: none })))).toBe(false);
    expect(allDone(firstSteps([], complete))).toBe(true);
  });

  it("menüdeki Kurulum listeyle aynı adımlara bakar: yapılacak varsa eksik, hepsi ölçüldüyse tamam, yoksa bilinmiyor", () => {
    const state = (i: FirstStepInputs, purposes: Parameters<typeof firstSteps>[0] = []) => setupState(firstSteps(purposes, i));
    expect(state(inputs())).toBe("missing");
    expect(state(complete)).toBe("done");
    expect(state({ ...complete, indexing: { state: "unavailable" } })).toBe("unknown");
    expect(state({ ...complete, setup: { state: "loading" } })).toBe("unknown");
    // Yalnız mobil: proje ve Search Console istenmez, mağaza hesabı bağlanınca biter.
    expect(state(inputs(), ["mobil"])).toBe("missing");
    expect(state(inputs({ storeAccounts: ok([{ id: 1, last_test_ok: true }]) }), ["mobil"])).toBe("done");
    // Bağlantı denemesi başarısız olan hesap bağlı değildir; hesaplar okunamıyorsa tamam da eksik de denmez.
    expect(state(inputs({ storeAccounts: ok([{ id: 1, last_test_ok: false }]) }), ["mobil"])).toBe("missing");
    expect(state(inputs({ storeAccounts: { state: "unavailable" } }), ["mobil"])).toBe("unknown");
    // Uygulaması zaten ekli olan kullanıcıda hesap olmasa da adım tamamdır.
    expect(state(inputs({ apps: ok([{ id: 1 }]), storeAccounts: { state: "loading" } }), ["mobil"])).toBe("done");
    expect(state(inputs({ apps: ok([{ id: 1 }]) }), ["mobil", "blog"])).toBe("missing");
  });
});
