# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""İndeksleme Etkinlik paneli (Faz 19c): şu an yapılan, sırada bekleyen ve yeni biten işler.

Sıradaki her iş için NEDEN beklediği hesaplanır (aynı kaynağı tutan çalışan iş, önündeki iş sayısı, ağ yok,
yeniden deneme zamanı). Bitmiş işlerin sonucu tek satır Türkçe özete çevrilir; başarısız işe sonraki adım
önerisi eklenir. Veri yalnızca okunur; hiçbir dış ağ isteği yapılmaz.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from pcc.i18n import tr_int
from pcc.indexing import model
from pcc.timeutil import now_iso

if TYPE_CHECKING:
    from pcc.services import Services

ACTIVE = ("queued", "retrying", "running")
_FIELDS = ("id", "kind", "title_tr", "project_id", "status", "attempts", "max_attempts", "progress",
           "progress_text", "error", "created_at", "started_at", "finished_at", "run_after", "priority",
           "resource_key", "result_json")

RESOURCE_TR = {
    "crawl": "site tarayıcısı",
    "gsc": "Search Console senkronu",
    "gsc-inspect": "URL Denetimi",
    "indexing-sync": "motor eşitlemesi",
    "indexing-send": "dizine ekleme gönderimi",
    "indexing-sitemap": "sitemap gönderimi",
}

_HINTS = (
    ("Google hesabı bağlı değil", "Bağlantılar sekmesinden Google'a bağlanın."),
    ("Search Console izni",
     "Bağlantılar sekmesinden Google'a yeniden bağlanın ve Search Console kutusunu işaretleyin."),
    ("oturumu geçersiz", "Bağlantılar sekmesinden Google'a yeniden bağlanın."),
    ("Bing", "Bağlantılar sekmesinden Bing anahtarını denetleyin."),
    ("Yandex", "Bağlantılar sekmesinden Yandex belirtecini denetleyin."),
    ("Chrome", "Bağlantılar sekmesinden Chrome girişini denetleyin."),
    ("gsc-panel", "gsc-panel işi bitince yeniden deneyin."),
    ("kota", "Google hakkı yaklaşık 24 saatte açılıyor; DevKubbe 3 saatte bir kendiliğinden yeniden sorar."),
)


def is_indexing_kind(kind: str) -> bool:
    return kind.startswith(("indexing.", "gsc.")) or kind == "crawl.sitemaps"


def _where_kinds() -> str:
    return "(kind LIKE 'indexing.%' OR kind LIKE 'gsc.%' OR kind = 'crawl.sitemaps')"


def next_step(error: str | None) -> str | None:
    if not error:
        return None
    low = error.lower()
    for needle, hint in _HINTS:
        if needle.lower() in low:
            return hint
    return "Adımları açıp ayrıntıya bakın; sorun geçiciyse yeniden deneyin."


def summarize(svc: Services, job: dict[str, Any], result: dict[str, Any] | None) -> str | None:
    """Biten işin sonucunu tek satır Türkçe özete çevirir (bilinmeyen tür: None)."""
    kind = job["kind"]
    r = result or {}
    if kind == "indexing.engine_sync":
        lines = [model.engine_sync_line(e, v) for e, v in r.items() if isinstance(v, dict)]
        return " · ".join(lines) or None
    if kind == "crawl.sitemaps":
        since = job.get("started_at") or job["created_at"]
        row = svc.db.one(
            "SELECT count(*) AS n, count(DISTINCT project_id) AS s FROM sitemaps"
            " WHERE fetched_at >= ? AND (? IS NULL OR project_id = ?)",
            (since, job.get("project_id"), job.get("project_id"))) or {"n": 0, "s": 0}
        n, sites = int(row["n"]), int(row["s"])
        text = f"{tr_int(n)} sitemap okundu ({tr_int(sites)} site)" if n else "Okunan sitemap yok"
        if r.get("status") and r["status"] not in ("done", "completed"):
            text += f" · tarama durumu: {r['status']}"
        return text
    if kind == "gsc.inspect":
        if "inspected" not in r:
            return None
        text = (f"{tr_int(r['inspected'])} adres denetlendi: {tr_int(r.get('indexed', 0))} dizinde, "
                f"{tr_int(r.get('not_indexed', 0))} dizinde değil")
        if r.get("errors"):
            text += f" · {tr_int(r['errors'])} hata"
        if r.get("stopped_tr"):
            text += f" · durdu: {r['stopped_tr']}"
        return text
    if kind == "indexing.send":
        text = f"{tr_int(r.get('sent', 0))} adres gönderildi"
        return f"{text} · {r['error_tr']}" if r.get("error_tr") else text
    if kind == "indexing.sitemap_submit":
        res = r.get("results") or {}
        return (f"{tr_int(res.get('submitted', 0))} sitemap gönderildi, {tr_int(res.get('failed', 0))} hata, "
                f"{tr_int(res.get('skipped', 0))} atlandı")
    if kind == "gsc.sync":
        ing = r.get("ingested") or {}
        if not ing:
            return None
        return (f"{tr_int(ing.get('page_daily', 0))} sayfa-gün, {tr_int(ing.get('query_daily', 0))} sorgu-gün"
                " satırı alındı")
    return None


def has_problems(job: dict[str, Any], result: dict[str, Any] | None) -> bool:
    """İş bitti ama sonucu sorunlu (hata, durma, başarısız gönderim): arayüz başarı rengi yerine uyarı gösterir."""
    kind, r = job["kind"], result or {}
    if kind == "indexing.engine_sync":
        return any(isinstance(v, dict) and v.get("errors") for v in r.values())
    if kind == "crawl.sitemaps":
        return bool(r.get("status")) and r["status"] not in ("done", "completed")
    if kind == "gsc.inspect":
        return bool(r.get("errors") or r.get("stopped_tr"))
    if kind == "indexing.send":
        return bool(r.get("error_tr"))
    if kind == "indexing.sitemap_submit":
        return bool((r.get("results") or {}).get("failed"))
    return False


def _wait_info(svc: Services, job: dict[str, Any], running: list[dict[str, Any]], queued: list[dict[str, Any]],
               names: dict[int, str]) -> dict[str, Any]:
    now = now_iso()
    res = job.get("resource_key")
    blockers = [b for b in running if res and b.get("resource_key") == res]
    ahead = [q for q in queued if res and q.get("resource_key") == res and q["id"] != job["id"]
             and (q["priority"], q["id"]) < (job["priority"], job["id"])]
    network = svc.registry.has(job["kind"]) and svc.registry.get(job["kind"]).requires_network
    if job.get("run_after") and job["run_after"] > now:
        reason = f"Yeniden deneme zamanı bekleniyor ({job['run_after'][11:16]} UTC)"
    elif network and not svc.net.online:
        reason = "İnternet bağlantısı yok; bağlantı gelince başlayacak"
    elif blockers or ahead:
        what = RESOURCE_TR.get(str(res), str(res))
        first = blockers[0] if blockers else ahead[0]
        who = first["title_tr"] + (f" ({names[first['project_id']]})" if first.get("project_id") in names else "")
        reason = f"Aynı kaynağı ({what}) kullanan iş sürüyor: {who}"
        if ahead:
            reason += f" · önünde {len(ahead)} iş var"
    else:
        reason = "Boş işçi bekleniyor; birazdan başlayacak"

    def brief(x: dict[str, Any]) -> dict[str, Any]:
        return {"id": x["id"], "kind": x["kind"], "title_tr": x["title_tr"], "status": x["status"],
                "project_name": names.get(x["project_id"]) if x.get("project_id") else None,
                "progress": x["progress"], "progress_text": x["progress_text"]}

    return {"position": len(ahead) + 1, "ahead": len(ahead), "reason_tr": reason,
            "blockers": [brief(b) for b in blockers] + [brief(a) for a in ahead[:5]]}


def activity(svc: Services, *, project_id: int | None = None, limit: int = 15) -> dict[str, Any]:
    cols = ", ".join(_FIELDS)
    names = {int(r["id"]): str(r["name"]) for r in svc.db.query("SELECT id, name FROM projects")}
    marks = ",".join("?" * len(ACTIVE))
    # Engel hesabı için TÜM etkin işler gerekir (ör. Blog Merkezi'nin sayfa kontrolleri aynı tarayıcıyı tutar).
    all_active = svc.db.query(f"SELECT {cols} FROM jobs WHERE status IN ({marks}) ORDER BY priority, id",  # noqa: S608
                              ACTIVE)
    running = [j for j in all_active if j["status"] == "running"]
    queued = [j for j in all_active if j["status"] != "running"]
    scope = " AND (project_id IS NULL OR project_id = ?)" if project_id else ""
    params: tuple[Any, ...] = (project_id,) if project_id else ()
    recent = svc.db.query(
        f"SELECT {cols} FROM jobs WHERE {_where_kinds()} AND status NOT IN ({marks}){scope}"  # noqa: S608
        " ORDER BY id DESC LIMIT ?", (*ACTIVE, *params, max(1, min(limit, 50))))

    def shape(j: dict[str, Any]) -> dict[str, Any]:
        raw = j.pop("result_json", None)
        try:
            result = json.loads(raw) if raw else None
        except ValueError:
            result = None
        out = {**j, "project_name": names.get(j["project_id"]) if j.get("project_id") else None,
               "resource_tr": RESOURCE_TR.get(str(j.get("resource_key")), j.get("resource_key")),
               "summary_tr": None, "hint_tr": None, "wait": None, "problems": False}
        if j["status"] == "completed":
            res = result if isinstance(result, dict) else None
            out["summary_tr"] = summarize(svc, j, res)
            out["problems"] = has_problems(j, res)
        elif j["status"] == "failed":
            out["hint_tr"] = next_step(j.get("error"))
        elif j["status"] in ("queued", "retrying"):
            out["wait"] = _wait_info(svc, j, running, queued, names)
        return out

    active = [j for j in all_active if is_indexing_kind(j["kind"])
              and (not project_id or j["project_id"] in (None, project_id))]
    return {"active": [shape(dict(j)) for j in active], "recent": [shape(dict(j)) for j in recent],
            "online": bool(svc.net.online), "server_time": now_iso()}


def sites_overview(svc: Services) -> list[dict[str, Any]]:
    """Genel Bakış matrisi: etkin her proje için dizin sayıları, açık partiler ve son etkinlik (salt okuma)."""
    projects = svc.db.query("SELECT id, name FROM projects WHERE status='active' ORDER BY name COLLATE TR")
    insp = {r["project_id"]: r for r in svc.db.query(
        "SELECT project_id, count(*) AS total, sum(verdict='PASS') AS indexed, max(inspected_at) AS last_at"
        " FROM url_inspection_latest GROUP BY project_id")}
    in_sitemap = {r["project_id"]: r["n"] for r in svc.db.query(
        "SELECT project_id, count(*) AS n FROM pages WHERE in_sitemap=1 GROUP BY project_id")}
    stats: dict[int, dict[str, Any]] = {}
    for r in svc.db.query(
            "SELECT s.project_id, s.engine, s.date, s.in_index, s.excluded FROM engine_index_stats s"
            " JOIN (SELECT project_id, engine, max(date) AS d FROM engine_index_stats GROUP BY 1, 2) m"
            " ON m.project_id=s.project_id AND m.engine=s.engine AND m.d=s.date"):
        stats.setdefault(r["project_id"], {})[r["engine"]] = {"date": r["date"], "in_index": r["in_index"],
                                                              "excluded": r["excluded"]}
    batches = {r["project_id"]: r["n"] for r in svc.db.query(
        "SELECT project_id, count(*) AS n FROM index_batches WHERE status='pending_approval' GROUP BY project_id")}
    # Son etkinlik: projeye bağlı işler + tüm siteleri kapsayan işlerin projede bıraktığı izler (sitemap okuma,
    # motor eşitlemesi, sitemap gönderim partisi). Projesiz iş belirli bir projeye yazılmadığı için iz okunur.
    last: dict[int, str] = {}
    for sql in (
        f"SELECT project_id, max(coalesce(finished_at, started_at, created_at)) AS at FROM jobs"  # noqa: S608
        f" WHERE {_where_kinds()} AND project_id IS NOT NULL GROUP BY project_id",
        "SELECT project_id, max(fetched_at) AS at FROM sitemaps GROUP BY project_id",
        "SELECT project_id, max(last_sync_at) AS at FROM engine_sites WHERE project_id IS NOT NULL"
        " GROUP BY project_id",
        "SELECT i.project_id, max(coalesce(j.finished_at, j.started_at, j.created_at)) AS at"
        " FROM sitemap_submit_items i JOIN sitemap_submit_runs r ON r.id=i.run_id JOIN jobs j ON j.id=r.job_id"
        " GROUP BY i.project_id",
    ):
        for r in svc.db.query(sql):
            if r["at"] and r["at"] > last.get(r["project_id"], ""):
                last[r["project_id"]] = r["at"]
    # Elle bağlanan mülk ya da eşitlemede alan adıyla eşleşen Google mülkü (IndexingService._property ile aynı).
    props = {r["project_id"] for r in svc.db.query(
        "SELECT project_id FROM project_connections WHERE kind='gsc'"
        " UNION SELECT project_id FROM engine_sites WHERE engine='google' AND project_id IS NOT NULL")}
    from pcc.gsc.panel import sitemap_page_counts  # dizin sayısı tanımı tek yerde (Faz 55)

    official = sitemap_page_counts(svc.db)
    out = []
    for p in projects:
        pid = int(p["id"])
        i = insp.get(pid)
        out.append({
            "project_id": pid, "project_name": p["name"], "has_gsc": pid in props,
            "sitemap_pages": int(in_sitemap.get(pid, 0)),
            # `inspection`: tüm denetim kayıtları (eski/etkin olmayan adresler dahil). Faz 55: tek sayı gereken
            # yerde resmî olan `sitemap_inspection` (sitemap'teki sayfalar · URL Denetimi) gösterilir.
            "inspection": {"total": int(i["total"]), "indexed": int(i["indexed"] or 0),
                           "last_at": i["last_at"]} if i else None,
            "sitemap_inspection": official.get(pid),
            "engines": {e: stats.get(pid, {}).get(e) for e in model.ENGINES},
            "pending_batches": int(batches.get(pid, 0)),
            "last_activity_at": last.get(pid),
        })
    return out
