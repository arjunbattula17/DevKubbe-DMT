# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Trafik > site ayrıntısı > Dizin: "Son işlemler" listesi (Faz 40).

Kullanıcının bu sayfadaki tıklamaları tek kronolojik listede toplanır:
- "Raporu şimdi oku": elle başlatılan `indexing.google_report` işleri (bu projeyi ya da tüm projeleri kapsayan),
- "Sorunu çöz": `gsc_fix_actions` kind='coz' satırları; tek tıklamada açılan satırlar bir işlemde gruplanır,
  aynı tıklamanın başlattığı Claude düzeltme çalışması işleme bağlanır,
- "Düzeltmeyi uygula": `gsc_fix_actions` kind='dogrula' satırları (öneri + onay/ret + Chrome sonucu),
- sitemap gönderim istekleri.

Yalnız okunur; hiçbir dış istek yapılmaz. Durumu bilinmeyen bir iş "tamam" gösterilmez (kural 6).
"""

from __future__ import annotations

import json
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from pcc.timeutil import parse_iso

if TYPE_CHECKING:
    from pcc.services import Services

# Aynı tıklamanın satırları birkaç saniye içinde yazılır (neden başına bir satır); iki ayrı tıklama
# pratikte bu kadar yakın olmaz.
CLICK_GAP = timedelta(seconds=10)
# Claude çalışması "Sorunu çöz" satırlarından hemen sonra açılır (bkz. ReasonsService.solve).
CLAUDE_GAP = timedelta(seconds=60)

JOB_STATUS_TR = {
    "queued": "Kuyrukta",
    "retrying": "Yeniden denenecek",
    "running": "Okunuyor",
    "completed": "Tamamlandı",
    "failed": "Başarısız",
    "cancelled": "İptal edildi",
    "interrupted": "Yarıda kaldı",
}
FIX_STATUS_TR = {
    "onay_bekliyor": "Onay bekliyor",
    "reddedildi": "Reddedildi",
    "calisiyor": "Çalışıyor",
    "tamam": "Tamam",
    "zaten_suruyor": "Zaten sürüyor",
    "desteklenmiyor": "Desteklenmiyor",
    "hata": "Hata",
}
FIX_STATE = {
    "onay_bekliyor": "waiting",
    "reddedildi": "neutral",
    "calisiyor": "active",
    "tamam": "ok",
    "zaten_suruyor": "ok",
    "desteklenmiyor": "neutral",
    "hata": "bad",
}
CLAUDE_STATUS_TR = {"kuyrukta": "Kuyrukta", "calisiyor": "Çalışıyor", "tamam": "Tamam", "hata": "Hata",
                    "iptal": "İptal edildi"}
CLAUDE_STATE = {"kuyrukta": "active", "calisiyor": "active", "tamam": "ok", "hata": "bad", "iptal": "neutral"}
SITEMAP_STATE = {"pending_approval": "waiting", "approved": "active", "submitted": "ok", "rejected": "neutral"}
SITEMAP_STATUS_TR = {"pending_approval": "Onay bekliyor", "approved": "Onaylandı", "submitted": "Gönderildi",
                     "rejected": "Reddedildi"}
# Grup durumu: en "dikkat isteyen" satırın durumu öne çıkar.
_STATE_ORDER = ("active", "waiting", "bad", "ok", "neutral")
KINDS = ("rapor", "coz", "dogrula", "claude", "sitemap")


def _json(text: str | None) -> dict[str, Any]:
    if not text:
        return {}
    try:
        value = json.loads(text)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _line(text_tr: str, status_tr: str | None = None, state: str | None = None) -> dict[str, Any]:
    return {"text_tr": text_tr, "status_tr": status_tr, "state": state}


def _report_items(svc: Services, project_id: int) -> list[dict[str, Any]]:
    rows = svc.db.query(
        "SELECT id, status, payload_json, result_json, error, progress, progress_text, created_at, finished_at"
        " FROM jobs WHERE kind='indexing.google_report' ORDER BY id DESC LIMIT 200")
    items = []
    for j in rows:
        payload = _json(j["payload_json"])
        if not payload.get("manual"):
            continue  # günlük otomatik okuma kullanıcı tıklaması değildir
        pids = payload.get("project_ids")
        if pids and project_id not in [int(x) for x in pids]:
            continue
        scope = "Bu site" if pids else "Tüm siteler"
        status = j["status"]
        state = {"queued": "active", "retrying": "active", "running": "active", "completed": "ok"}.get(status, "bad")
        status_tr = JOB_STATUS_TR.get(status, status)
        lines = [_line(f"Kapsam: {scope}")]
        if status in ("queued", "retrying", "running"):
            if j["progress_text"]:
                lines.append(_line(str(j["progress_text"])))
        elif status == "completed":
            result = _json(j["result_json"])
            errors = [e for e in result.get("errors") or [] if e.get("project_id") == project_id]
            if result.get("skipped_tr"):
                state, status_tr = "neutral", "Atlandı"
                lines.append(_line(str(result["skipped_tr"])))
            elif errors:
                state, status_tr = "bad", "Okunamadı"
                lines += [_line(str(e.get("error_tr") or ""), None, "bad") for e in errors]
            elif project_id in (result.get("read") or []):
                status_tr = "Okundu"
            else:
                # İş bitti ama bu site sonuçta yok (ör. mülk tanımlı değil); "okundu" denmez.
                state, status_tr = "neutral", "Bu site okunmadı"
        elif j["error"]:
            lines.append(_line(str(j["error"]), None, "bad"))
        items.append({
            "key": f"rapor-{j['id']}", "kind": "rapor", "at": j["created_at"], "finished_at": j["finished_at"],
            "state": state, "status_tr": status_tr, "summary_tr": f"Search Console raporu — {scope.lower()}",
            "progress": j["progress"] if state == "active" else None, "count": 1, "lines": lines,
        })
    return items


def _group_actions(rows: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Artan sırada gelen satırları tıklama başına gruplar (aynı tür, aynı kişi, aralarında CLICK_GAP'ten az)."""
    groups: list[list[dict[str, Any]]] = []
    for r in rows:
        last = groups[-1][-1] if groups else None
        if (last is not None and last["kind"] == r["kind"] and last["requested_by"] == r["requested_by"]
                and parse_iso(r["created_at"]) - parse_iso(last["created_at"]) <= CLICK_GAP):
            groups[-1].append(r)
        else:
            groups.append([r])
    return groups


def _group_state(states: list[str]) -> str:
    return min(states, key=_STATE_ORDER.index) if states else "neutral"


def _status_summary(rows: list[dict[str, Any]]) -> str:
    """Tek satırda o satırın durumu; birden çoksa "2 Tamam · 1 Hata" biçiminde dağılım."""
    if len(rows) == 1:
        return FIX_STATUS_TR.get(rows[0]["status"], rows[0]["status"])
    counts: dict[str, int] = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return " · ".join(f"{n} {FIX_STATUS_TR.get(s, s)}" for s, n in counts.items())


def _fix_items(svc: Services, project_id: int) -> list[dict[str, Any]]:
    rows = svc.db.query(
        "SELECT a.*, r.reason_tr FROM gsc_fix_actions a LEFT JOIN gsc_index_reasons r ON r.id=a.reason_id"
        " WHERE a.project_id=? ORDER BY a.id DESC LIMIT 500", (project_id,))
    rows.reverse()
    claude_runs = svc.db.query(
        "SELECT id, status, result_tr, error_tr, created_at, finished_at FROM claude_fix_runs WHERE project_id=?"
        " ORDER BY id DESC LIMIT 100", (project_id,))
    used_runs: set[int] = set()
    items = []
    for group in _group_actions(rows):
        kind = group[0]["kind"]
        states = [FIX_STATE.get(r["status"], "neutral") for r in group]
        lines = [_line(str(r["reason_tr"] or "Kaldırılmış neden") + (f" — {r['result_tr']}" if r["result_tr"] else ""),
                       FIX_STATUS_TR.get(r["status"], r["status"]), FIX_STATE.get(r["status"], "neutral"))
                 for r in group]
        status_tr = _status_summary(group)
        if kind == "coz":
            start = parse_iso(group[0]["created_at"])
            end = parse_iso(group[-1]["created_at"]) + CLAUDE_GAP
            run = next((c for c in claude_runs if c["id"] not in used_runs
                        and start <= parse_iso(c["created_at"]) <= end), None)
            if run is not None:
                used_runs.add(run["id"])
                note = run["error_tr"] or run["result_tr"]
                c_state = CLAUDE_STATE.get(run["status"], "neutral")
                lines.append(_line(f"Claude ile düzeltme #{run['id']}" + (f" — {note}" if note else ""),
                                   CLAUDE_STATUS_TR.get(run["status"], run["status"]), c_state))
                states.append(c_state)
        n = len(group)
        # Tür rozeti arayüzde ayrıca yazılır ("Sorunu çöz"/"Düzeltmeyi uygula"); özet yalnız kapsamı söyler.
        summary = str(group[0]["reason_tr"] or "Kaldırılmış neden") if n == 1 else f"{n} neden"
        finished = [r["finished_at"] or r["decided_at"] for r in group]
        items.append({
            "key": f"{kind}-{group[0]['id']}", "kind": kind, "at": group[0]["created_at"],
            "finished_at": None if any(f is None for f in finished) else max(f for f in finished if f),
            "state": _group_state(states), "status_tr": status_tr, "summary_tr": summary, "progress": None,
            "count": n, "lines": lines,
        })
    # Bir "Sorunu çöz" grubuna bağlanamayan Claude çalışmaları (ör. "Yeniden dene") ayrı işlem olarak görünür.
    for run in claude_runs:
        if run["id"] in used_runs:
            continue
        note = run["error_tr"] or run["result_tr"]
        items.append({
            "key": f"claude-{run['id']}", "kind": "claude", "at": run["created_at"], "finished_at": run["finished_at"],
            "state": CLAUDE_STATE.get(run["status"], "neutral"),
            "status_tr": CLAUDE_STATUS_TR.get(run["status"], run["status"]),
            "summary_tr": f"Çalışma #{run['id']}", "progress": None, "count": 1,
            "lines": [_line(note)] if note else [],
        })
    return items


def _sitemap_items(svc: Services, project_id: int) -> list[dict[str, Any]]:
    rows = svc.db.query(
        "SELECT id, sitemap_url, status, requested_at, decided_at, note_tr FROM gsc_sitemap_submissions"
        " WHERE project_id=? ORDER BY id DESC LIMIT 50", (project_id,))
    return [{
        "key": f"sitemap-{r['id']}", "kind": "sitemap", "at": r["requested_at"], "finished_at": r["decided_at"],
        "state": SITEMAP_STATE.get(r["status"], "neutral"),
        "status_tr": SITEMAP_STATUS_TR.get(r["status"], r["status"]), "summary_tr": r["sitemap_url"],
        "progress": None, "count": 1, "lines": [_line(r["note_tr"])] if r["note_tr"] else [],
    } for r in rows]


def recent_activity(svc: Services, project_id: int, *, limit: int = 30) -> dict[str, Any]:
    items = _report_items(svc, project_id) + _fix_items(svc, project_id) + _sitemap_items(svc, project_id)
    items.sort(key=lambda i: (parse_iso(i["at"]), i["key"]), reverse=True)
    last: dict[str, dict[str, Any] | None] = dict.fromkeys(KINDS)
    for item in items:
        if last[item["kind"]] is None:
            last[item["kind"]] = item
    return {"items": items[:limit], "total": len(items), "last": last,
            "active": any(i["state"] == "active" for i in items[:limit])}
