// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Faz 66: bildirim türü → ses eşlemesi; aynı anda gelenlerde en acil ses, tanınmayan tür sessiz. */
import { describe, expect, it } from "vitest";
import { pickSound, soundRuleFor } from "./useNotificationSounds";

describe("bildirim sesleri", () => {
  it("türü olay ve sese çevirir; uygulama ve gelen mesaj kendi sesinde kalır, tanınmayan tür sessiz", () => {
    expect(soundRuleFor({ kind: "coolify.deploy_ok" })).toEqual({ event: "deploy", sound: "launch" });
    expect(soundRuleFor({ kind: "site.alert" })).toEqual({ event: "siteAlert", sound: "siren" });
    expect(soundRuleFor({ kind: "task.mention" })).toEqual({ event: "tasks", sound: "ping" });
    expect(soundRuleFor({ kind: "claude.fix_done" })).toEqual({ event: "claude", sound: "complete" });
    expect(soundRuleFor({ kind: "appstore.review" })).toBeNull();
    expect(soundRuleFor({ kind: "inbox.new" })).toBeNull();
    expect(soundRuleFor({ kind: "notifications.daily_summary" })).toBeNull();
  });

  it("aynı yenilemede birden çok bildirim: tek ses, en acil olan", () => {
    expect(pickSound([{ kind: "task.assigned" }, { kind: "coolify.deploy_ok" }, { kind: "site.alert" }])).toEqual({ event: "siteAlert", sound: "siren" });
    expect(pickSound([{ kind: "task.assigned" }, { kind: "claude.fix_done" }])).toEqual({ event: "claude", sound: "complete" });
    expect(pickSound([{ kind: "job.failed" }])).toBeNull();
    expect(pickSound([])).toBeNull();
  });
});
