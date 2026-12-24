// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Şart durumunun simgesi (sayfa tanıtımı ve "İlk adımlarınız"). */
import { Check, CircleDashed, HelpCircle, Hourglass, TriangleAlert } from "lucide-react";
import type { ReqState } from "./requirements";

export const REQ_ICON: Record<ReqState, typeof Check> = {
  ok: Check, missing: CircleDashed, waiting: Hourglass, collecting: Hourglass, loading: Hourglass, failed: TriangleAlert, error: TriangleAlert,
  unknown: HelpCircle,
};
