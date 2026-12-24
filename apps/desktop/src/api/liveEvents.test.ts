// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Faz 64: canlı olay akışı bekçisi ve olay → sorgu tazeleme kuralları. */
import { QueryClient } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";
import { setEndpoint, streamEvents } from "./client";
import { createEventHandler, doneKeys } from "./liveEvents";
import type { CoreEvent, Job } from "./types";

const ev = (type: string, data: Record<string, unknown> = {}): CoreEvent => ({ type, ts: "2026-11-06T10:00:00Z", data });

/** Gerçek fetch gibi: istek iptal edilince gövde akışı da hata verir. */
function sseFetch(chunks: string[]) {
  return vi.fn(async (_url: string, init: RequestInit) => {
    const enc = new TextEncoder();
    const body = new ReadableStream<Uint8Array>({
      start(controller) {
        for (const c of chunks) controller.enqueue(enc.encode(c));
        init.signal?.addEventListener("abort", () => controller.error(new DOMException("Aborted", "AbortError")));
      },
    });
    return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } });
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
  setEndpoint(null);
});

describe("olay akışı bekçisi", () => {
  it("sessiz kalan akış kesilir ve döner (çağıran yeniden bağlanır)", async () => {
    setEndpoint({ baseUrl: "http://pcc.test", token: "t", kind: "local" });
    vi.stubGlobal("fetch", sseFetch([`data: ${JSON.stringify(ev("hello", { online: true }))}\n\n`]));
    const got: string[] = [];
    const onOpen = vi.fn();
    const started = Date.now();
    await streamEvents((e) => got.push(e.type), new AbortController().signal, { idleMs: 150, onOpen });
    expect(got).toEqual(["hello"]);
    expect(onOpen).toHaveBeenCalledOnce();
    expect(Date.now() - started).toBeLessThan(3000);
  });

  it("dışarıdan iptal edilince sessizce döner", async () => {
    setEndpoint({ baseUrl: "http://pcc.test", token: "t", kind: "local" });
    vi.stubGlobal("fetch", sseFetch([": ping\n\n"]));
    const ctrl = new AbortController();
    const run = streamEvents(() => undefined, ctrl.signal, { idleMs: 60_000 });
    setTimeout(() => ctrl.abort(), 50);
    await expect(run).resolves.toBeUndefined();
  });
});

function setup() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidate = vi.fn();
  const onHello = vi.fn();
  const handle = createEventHandler(qc, { invalidate, setOnline: vi.fn(), notify: vi.fn(), onHello });
  const keys = () => invalidate.mock.calls.map((c) => JSON.stringify(c[0] ?? "HEPSI"));
  return { qc, invalidate, onHello, handle, keys };
}

const job = (over: Partial<Job>): Job => ({
  id: 7, kind: "crawl.run", title_tr: "Tarama", project_id: 1, status: "running", attempts: 1, max_attempts: 1,
  progress: 0.1, progress_text: "başladı", error: null, created_at: "2026-11-06T09:00:00Z", started_at: null,
  finished_at: null, run_after: "2026-11-06T09:00:00Z", priority: 0, ...over,
});

describe("olay → sorgu tazeleme", () => {
  it("job.progress listeyi yeniden istemez, satırı yerinde yamar", () => {
    const { qc, invalidate, handle } = setup();
    qc.setQueryData(["jobs", "list", "all"], [job({})]);
    handle(ev("job.progress", { id: 7, progress: 0.5, progress_text: "yarısı" }));
    expect(invalidate).not.toHaveBeenCalled();
    expect(qc.getQueryData<Job[]>(["jobs", "list", "all"])?.[0]).toMatchObject({ progress: 0.5, progress_text: "yarısı" });
  });

  it("aynı durumla gelen job.updated yama sayılır; durum değişince liste ve iş verisi yenilenir", () => {
    const { qc, handle, keys, invalidate } = setup();
    qc.setQueryData(["jobs", "list", "all"], [job({})]);
    handle(ev("job.updated", { id: 7, kind: "images.fetch", status: "running" }));
    invalidate.mockClear();
    handle(ev("job.updated", { id: 7, kind: "images.fetch", status: "running", progress_text: "ajan nabzı" }));
    expect(invalidate).not.toHaveBeenCalled();
    expect(qc.getQueryData<Job[]>(["jobs", "list", "all"])?.[0]?.progress_text).toBe("ajan nabzı");
    handle(ev("job.updated", { id: 7, kind: "images.fetch", status: "completed" }));
    expect(keys()).toEqual(expect.arrayContaining(['["jobs"]', '["images"]', '["overview"]']));
  });

  it("tarama bitince görsel ve genel bakış verisi de yenilenir", () => {
    const { handle, keys } = setup();
    handle(ev("crawl.finished", { project_id: 1 }));
    expect(keys()).toEqual(expect.arrayContaining(['["crawl"]', '["images"]', '["overview"]', '["blog"]', '["indexing","sitemaps"]', '["setup"]']));
  });

  it("proje, kural, strateji olayı ve tarama işinin başlaması kurulum durumunu yeniler", () => {
    for (const type of ["project.created", "strategy.updated", "rules.updated"]) {
      const { handle, keys } = setup();
      handle(ev(type));
      expect(keys(), type).toContain('["setup"]');
    }
    const { handle, keys } = setup();
    handle(ev("job.updated", { id: 7, kind: "crawl.project", status: "running" }));
    expect(keys()).toContain('["setup"]');
    const other = setup();
    other.handle(ev("job.updated", { id: 8, kind: "images.fetch", status: "running" }));
    expect(other.keys()).not.toContain('["setup"]');
  });

  it("yedek doğrulanınca yedek listesi ve sağlık kontrolü yenilenir", () => {
    const { handle, keys } = setup();
    handle(ev("backup.verified", { id: 3, status: "ok" }));
    expect(keys()).toEqual(expect.arrayContaining(['["backups"]', '["health"]']));
  });

  it("Google hakkı yoklaması Trafik'i yenilemez", () => {
    const { handle, keys } = setup();
    handle(ev("job.updated", { id: 9, kind: "indexing.google_quota_tick", status: "running" }));
    handle(ev("job.updated", { id: 9, kind: "indexing.google_quota_tick", status: "completed" }));
    expect(keys().some((k) => k.startsWith('["traffic"'))).toBe(false);
    expect(keys()).not.toContain('["indexing"]');
    expect(doneKeys("indexing.google_quota_tick")).toEqual([["indexing", "quota"], ["indexing", "status"]]);
  });

  it("Gündem Radarı işleri ve makale oturumu radar sorgularını yeniler", () => {
    expect(doneKeys("radar.fetch")).toEqual([["radar"]]);
    expect(doneKeys("radar.evaluate")).toEqual([["radar"]]);
    expect(doneKeys("claude.article_run")).toEqual([["claudeFixRuns"], ["claudeFixRun"], ["radar"], ["blog"]]);
    expect(doneKeys("claude.growth_run")).toEqual([["claudeFixRuns"], ["claudeFixRun"], ["growth"]]);
    expect(doneKeys("growth.cycle")).toEqual([["growth"]]);
  });

  it("hello her şeyi yeniler ama yerel repo listesi git fetch ile istenmez", async () => {
    const { qc, handle, invalidate, onHello } = setup();
    const fetchMock = vi.fn(async () => Response.json({ projects: [] }));
    vi.stubGlobal("fetch", fetchMock);
    setEndpoint({ baseUrl: "http://pcc.test", token: "t", kind: "local" });
    qc.setQueryData(["localrepo"], { projects: [] });
    handle(ev("hello", { online: true }));
    expect(onHello).toHaveBeenCalledOnce();
    expect(invalidate).toHaveBeenCalledWith();
    // Toplu yenileme yerel repoyu fetch'siz tazeler (createBatcher → invalidateEverything); burada doğrudan denenir.
    const { invalidateEverything } = await import("./liveEvents");
    const spy = vi.spyOn(qc, "invalidateQueries");
    invalidateEverything(qc);
    const pred = (spy.mock.calls[0]?.[0] as unknown as { predicate: (q: { queryKey: unknown[] }) => boolean }).predicate;
    expect(pred({ queryKey: ["localrepo"] })).toBe(false);
    expect(pred({ queryKey: ["traffic", "site", 1] })).toBe(true);
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalled());
    const urls = fetchMock.mock.calls.map((c) => String((c as unknown[])[0]));
    expect(urls.every((u) => !u.includes("fetch=true"))).toBe(true);
    expect(urls.some((u) => u.includes("/api/localrepo/pending?fetch=false"))).toBe(true);
  });

  it("push bitince deploy takibi ve yerel repo (fetch'siz) yenilenir", () => {
    const { handle, keys } = setup();
    handle(ev("localrepo.pushed", { project_id: 1 }));
    expect(keys()).toEqual(expect.arrayContaining(['["deployQueue"]', '["coolify"]']));
  });

  it("uyanma olayı her şeyi yeniler", () => {
    const { handle, invalidate } = setup();
    handle(ev("system.wake"));
    expect(invalidate).toHaveBeenCalledWith();
  });
});
