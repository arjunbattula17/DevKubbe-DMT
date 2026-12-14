// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Kontrol Kuyruğu (Faz 64): türler ve sorgular (`/api/review/*`). */
import { useQuery } from "@tanstack/react-query";
import { actions, useAction } from "@/api/hooks";
import { get } from "@/api/client";
import { useCore } from "@/api/core";

export type ReviewStatus = "bekliyor" | "inceleniyor" | "tamam" | "sorunlu" | "atlandi";
export type CellState = "bekliyor" | "tamam" | "sorun";
export type UiState = "ok" | "fail" | "error";
export const THEMES = ["light", "dark"] as const;
export const DEVICES = ["mobile", "tablet", "desktop"] as const;
export type Theme = (typeof THEMES)[number];
export type Device = (typeof DEVICES)[number];
export type CellKey = `${Theme}.${Device}`;
export const CELL_KEYS: CellKey[] = THEMES.flatMap((t) => DEVICES.map((d) => `${t}.${d}` as CellKey));
export const OPEN_STATUSES: ReviewStatus[] = ["bekliyor", "inceleniyor", "sorunlu"];

export interface ReviewCell {
  state: CellState;
  by: string | null;
  at: string | null;
  source: "user" | "claude" | null;
  note: string | null;
}

export interface ReviewUiTestResult {
  id: number;
  device: string;
  theme: Theme;
  status: UiState;
  has_screenshot: boolean;
  has_overflow: number | null;
  contrast_issues: unknown[];
  console_errors: unknown[];
  error_tr: string | null;
}

export interface ReviewUiTest {
  run_id: number;
  at: string;
  ok: number;
  fail: number;
  error: number;
  cells: Partial<Record<CellKey, UiState>>;
  fresh: boolean;
  results?: ReviewUiTestResult[];
}

export interface ReviewClaudeRun {
  id: number;
  status: string;
  error_tr: string | null;
  result_tr?: string | null;
  created_at: string;
  finished_at: string | null;
}

/** Şablon grubu üyeliği (Faz 74): aynı klasördeki sayfalar; her içerik türünden bir temsilci kontrol edilir. */
export interface ReviewTemplateMember {
  key: string;
  variant: string;
  variant_tr: string;
  representative: boolean;
  ready: boolean;
  text_tr: string | null;
}

export interface ReviewTemplateVariant {
  key: string;
  label_tr: string;
  count: number;
  open: number;
  rep_id: number;
  rep_path: string;
  rep_open: boolean;
  rep_state: "checked" | "problem" | "waiting";
}

export interface ReviewTemplate {
  project_id: number;
  key: string;
  open: number;
  done: number;
  variants: ReviewTemplateVariant[];
  ready_ids: number[];
  inspect_ids: number[];
  uitest_ids: number[];
  open_ids: number[];
}

export interface TemplateCompleteResult {
  key: string;
  ready: { id: number; path: string }[];
  blocked: { id: number; path: string; text_tr: string }[];
  closed: number[];
  coverage_approved?: number;
}

export interface ReviewItem {
  id: number;
  project_id: number;
  project_name: string | null;
  page_id: number | null;
  url: string;
  path: string;
  source: string;
  reason_tr: string;
  change_kind: string | null;
  fields: string[];
  fields_tr: string;
  change_count: number;
  last_change_at: string | null;
  status: ReviewStatus;
  open: boolean;
  cells: Record<CellKey, ReviewCell>;
  cell_counts: Record<CellState, number>;
  note_tr: string | null;
  claude_run_id: number | null;
  claude_note_tr: string | null;
  claude_at: string | null;
  claude_run: ReviewClaudeRun | null;
  uitest: ReviewUiTest | null;
  template?: ReviewTemplateMember | null;
  prev_item_id: number | null;
  created_at: string;
  created_by: string | null;
  updated_at: string;
  closed_at: string | null;
  closed_by: string | null;
}

export interface ReviewEvent {
  id: number;
  at: string;
  kind: string;
  detail_tr: string;
  actor: string | null;
}

export interface ReviewItemDetail extends ReviewItem {
  events: ReviewEvent[];
  history: { id: number; status: ReviewStatus; created_at: string; closed_at: string | null; reason_tr: string }[];
  coverage_tr?: string | null;
}

export interface ReviewList {
  items: ReviewItem[];
  total: number;
  limit: number;
  offset: number;
  templates?: ReviewTemplate[];
}

export interface ReviewSummary {
  open: number;
  bekliyor: number;
  inceleniyor: number;
  sorunlu: number;
  today: number;
  closed_today: number;
  in_claude: number;
  projects: { project_id: number; project_name: string; open: number; sorunlu: number }[];
}

export interface ReviewCount {
  open: number;
  sorunlu: number;
}

export interface ReviewSettings {
  projects: { project_id: number; project_name: string; auto_mode: string; updated_at: string | null; updated_by: string | null }[];
  default: string;
  modes: { key: string; label: string }[];
}

export interface InspectOutcome {
  started: { project_id: number; project_name: string | null; items: number; run_id: number | null }[];
  skipped: { project_id: number; project_name: string | null; items: number; run_id: number | null; text_tr: string }[];
}

export interface ReviewFilters {
  project_id?: number | null;
  status?: string;
  source?: string;
  q?: string;
  page_id?: number;
}

function useReady() {
  const { core, authed } = useCore();
  return core.state === "ready" && authed;
}

function query(filters: ReviewFilters): string {
  const p = new URLSearchParams();
  if (filters.project_id) p.set("project_id", String(filters.project_id));
  if (filters.status) p.set("status", filters.status);
  if (filters.source) p.set("source", filters.source);
  if (filters.q) p.set("q", filters.q);
  if (filters.page_id) p.set("page_id", String(filters.page_id));
  const s = p.toString();
  return s ? `?${s}` : "";
}

const INVALIDATE = [["review"]];

export const useReviewSummary = () =>
  useQuery({ queryKey: ["review", "summary"], queryFn: ({ signal }) => get<ReviewSummary>("/api/review/summary", signal), enabled: useReady(), refetchInterval: 60000 });

/** Sol menü rozeti için hafif sayaç (açık ve sorunlu kayıt). */
export const useReviewQueueCount = () =>
  useQuery({ queryKey: ["review", "count"], queryFn: ({ signal }) => get<ReviewCount>("/api/review/count", signal), enabled: useReady(), refetchInterval: 60000 });

export const useReviewItems = (filters: ReviewFilters, enabled = true) =>
  useQuery({
    queryKey: ["review", "items", filters],
    queryFn: ({ signal }) => get<ReviewList>(`/api/review/items${query(filters)}`, signal),
    enabled: useReady() && enabled,
  });

export const useReviewItem = (id: number | null) =>
  useQuery({
    queryKey: ["review", "item", id],
    queryFn: ({ signal }) => get<ReviewItemDetail>(`/api/review/items/${id}`, signal),
    enabled: useReady() && id !== null,
  });

export const useReviewSettings = (enabled: boolean) =>
  useQuery({ queryKey: ["review", "settings"], queryFn: ({ signal }) => get<ReviewSettings>("/api/review/settings", signal), enabled: useReady() && enabled });

export const useReviewAdd = () =>
  useAction(
    (body: { project_id?: number; url?: string; page_id?: number; note?: string }) =>
      actions.post<{ item: ReviewItemDetail; created: boolean }>("/api/review/items", body),
    INVALIDATE,
  );

export const useReviewSetStatus = () =>
  useAction(
    ({ id, status, note }: { id: number; status: ReviewStatus; note?: string }) =>
      actions.post<ReviewItemDetail>(`/api/review/items/${id}/status`, { status, note }),
    INVALIDATE,
  );

export const useReviewSetCells = () =>
  useAction(
    ({ id, cells }: { id: number; cells: Partial<Record<CellKey, CellState>> }) =>
      actions.post<ReviewItemDetail>(`/api/review/items/${id}/cells`, { cells }),
    INVALIDATE,
  );

export const useReviewSetNote = () =>
  useAction(({ id, note }: { id: number; note: string }) => actions.post<ReviewItemDetail>(`/api/review/items/${id}/note`, { note }), INVALIDATE);

export const useReviewUiTest = () =>
  useAction((id: number) => actions.post<{ jobs: { project_id: number; job_id: number }[] }>(`/api/review/items/${id}/uitest`, {}), [["review"], ["jobs"]]);

export const useReviewInspect = () =>
  useAction((itemIds: number[]) => actions.post<InspectOutcome>("/api/review/inspect", { item_ids: itemIds }), [["review"], ["jobs"], ["claude"]]);

export type BulkStatusAction = "atla" | "tamam" | "bekliyor";

export const useReviewBulkStatus = () =>
  useAction(
    ({ ids, action }: { ids: number[]; action: BulkStatusAction }) =>
      actions.post<{ updated: number[]; skipped: { id: number; text_tr: string }[] }>("/api/review/bulk", { item_ids: ids, action }),
    INVALIDATE,
  );

export const useReviewBulkUiTest = () =>
  useAction(
    (ids: number[]) => actions.post<{ jobs: { project_id: number; job_id: number }[] }>("/api/review/bulk", { item_ids: ids, action: "uitest" }),
    [["review"], ["jobs"]],
  );

export const useReviewSetMode = () =>
  useAction(
    ({ projectId, mode }: { projectId: number; mode: string }) => actions.post(`/api/review/settings/${projectId}`, { auto_mode: mode }),
    INVALIDATE,
  );

/** Şablon grubunu tamamla (Faz 74): `confirm: false` önizleme, `true` kapatır. */
export const useReviewTemplateComplete = () =>
  useAction(
    (body: { project_id: number; key: string; confirm: boolean }) =>
      actions.post<TemplateCompleteResult>("/api/review/templates/complete", body),
    INVALIDATE,
  );
