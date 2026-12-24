# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Tüm projeler özeti: Görseller, GEO, Performans (Core Web Vitals), Güvenlik, UI Testleri ve Search Console
için proje başına tek satır.

Yalnız mevcut veriyi okur; ağ kullanmaz. Ölçülmemiş değer `None` döner ve arayüzde "—" görünür (kural 6):
hiç taranmamış proje "sorunsuz" sayılmaz. Dış bağlantısı kapalı motorlar `engine_enabled=False` ile işaretlenir.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pcc.geo.model import BLOCKED_STATUSES
from pcc.gsc import compare
from pcc.performance.client import REAL_PSI_ENABLED
from pcc.timeutil import pacific_date, parse_iso, utcnow

if TYPE_CHECKING:
    from pcc.services import Services

AREAS = ("images", "geo", "performance", "security", "uitest", "gsc")


def _projects(svc: Services) -> list[dict[str, Any]]:
    return svc.db.query(
        "SELECT id, name, slug, primary_domain FROM projects WHERE status='active' ORDER BY name COLLATE TR")


def _base(p: dict[str, Any]) -> dict[str, Any]:
    return {"project_id": p["id"], "name": p["name"], "domain": p["primary_domain"]}


def _last_scan(svc: Services, table: str, project_id: int) -> dict[str, Any] | None:
    return svc.db.one(
        f"SELECT id, started_at, finished_at FROM {table} WHERE project_id=? AND status='done'"  # noqa: S608
        " ORDER BY started_at DESC LIMIT 1", (project_id,))


def images(svc: Services) -> dict[str, Any]:
    rows = []
    for p in _projects(svc):
        s = svc.images.summary(p["id"])
        rows.append({**_base(p), "crawled": s["crawled"], "total": s["total"], "fetched": s["fetched"],
                     "last_fetched_at": s["last_fetched_at"],
                     "counts": {f["kind"]: f["count"] for f in s["filters"]}})
    return {"engine_enabled": True, "rows": rows}


def geo(svc: Services) -> dict[str, Any]:
    db = svc.db
    rows = []
    # probe_blocked sütunu hata metnini tutar; engel, bot kimliğine dönen HTTP durumundan sayılır.
    marks = ", ".join("?" for _ in BLOCKED_STATUSES)
    for p in _projects(svc):
        scan = _last_scan(svc, "geo_scans", p["id"])
        row: dict[str, Any] = {**_base(p), "scanned_at": None}
        if scan:
            sid = scan["id"]
            bots = db.one("SELECT count(*) AS n, coalesce(sum(robots_allowed=0), 0) AS robots_blocked,"  # noqa: S608
                          f" coalesce(sum(probe_status IN ({marks})), 0) AS probe_blocked FROM geo_bot_access_results"
                          " WHERE scan_id=?", (*BLOCKED_STATUSES, sid)) or {}
            llms = db.one("SELECT count(*) AS hosts, coalesce(sum(present=1), 0) AS present"
                          " FROM geo_llms_txt_results WHERE scan_id=?", (sid,)) or {}
            ent = db.one("SELECT count(*) AS pages, coalesce(sum(has_qa=1), 0) AS qa,"
                         " coalesce(sum(has_author_schema=1), 0) AS author, coalesce(sum(has_date_schema=1), 0) AS date"
                         " FROM geo_entity_checks WHERE scan_id=?", (sid,)) or {}
            row.update(scanned_at=scan["finished_at"] or scan["started_at"], bots=bots["n"],
                       robots_blocked=bots["robots_blocked"], probe_blocked=bots["probe_blocked"],
                       llms_hosts=llms["hosts"], llms_present=llms["present"], entity_pages=ent["pages"],
                       qa_pages=ent["qa"], author_pages=ent["author"], date_pages=ent["date"])
        rows.append(row)
    return {"engine_enabled": True, "rows": rows}


def security(svc: Services) -> dict[str, Any]:
    db = svc.db
    rows = []
    for p in _projects(svc):
        scan = _last_scan(svc, "security_scans", p["id"])
        row: dict[str, Any] = {**_base(p), "scanned_at": None}
        if scan:
            sid = scan["id"]
            row.update(
                scanned_at=scan["finished_at"] or scan["started_at"],
                headers_missing=int(db.scalar(
                    "SELECT count(*) FROM security_header_results WHERE scan_id=? AND present=0", (sid,)) or 0),
                cookies_weak=int(db.scalar(
                    "SELECT count(*) FROM security_cookie_results WHERE scan_id=? AND (secure=0 OR http_only=0)",
                    (sid,)) or 0),
                cors_reflected=int(db.scalar(
                    "SELECT count(*) FROM security_cors_results WHERE scan_id=? AND reflected=1", (sid,)) or 0),
                exposed=int(db.scalar(
                    "SELECT count(*) FROM security_exposed_results WHERE scan_id=? AND exposed=1", (sid,)) or 0),
                tls_min_days=db.scalar(
                    "SELECT min(days_remaining) FROM security_tls_results WHERE scan_id=? AND reachable=1", (sid,)),
                tls_unreachable=int(db.scalar(
                    "SELECT count(*) FROM security_tls_results WHERE scan_id=? AND reachable=0", (sid,)) or 0),
            )
        # Günlük SSL kontrolü (izleme): güvenlik taraması yokken sertifika sütunu bu veriyle dolar. Hatalı kayıt
        # önce gelir; hiç kontrol edilmemişse alanlar None kalır ("—").
        daily = db.one("SELECT checked_at, not_after, error FROM tls_status WHERE project_id=?"
                       " ORDER BY (error IS NULL), not_after LIMIT 1", (p["id"],))
        row["tls_daily_checked_at"] = daily["checked_at"] if daily else None
        row["tls_daily_error"] = daily["error"] if daily else None
        row["tls_daily_days"] = ((parse_iso(daily["not_after"]) - utcnow()).days
                                 if daily and daily["not_after"] and not daily["error"] else None)
        rows.append(row)
    return {"engine_enabled": True, "rows": rows}


def performance(svc: Services) -> dict[str, Any]:
    rows = []
    for p in _projects(svc):
        pages = svc.performance.summary(p["id"])["pages"]
        measured = [x["latest"] for x in pages if x["measured"] and x["latest"]]

        def worst(key: str, items: list[dict[str, Any]] = measured) -> float | None:
            vals = [m[key] for m in items if m.get(key) is not None]
            return max(vals) if vals else None

        rows.append({**_base(p), "pages": len(pages), "measured": len(measured),
                     "last_measured_at": max((m["measured_at"] for m in measured), default=None),
                     "worst_lcp_ms": worst("lcp_ms"), "worst_inp_ms": worst("inp_ms"), "worst_cls": worst("cls")})
    return {"engine_enabled": REAL_PSI_ENABLED, "rows": rows}


def uitest(svc: Services) -> dict[str, Any]:
    rows = []
    for p in _projects(svc):
        latest = svc.uitest.latest(p["id"])
        run = latest["run"]
        row: dict[str, Any] = {**_base(p), "run_at": None, "status": None}
        if run:
            results = latest["results"]
            row.update(run_at=run["finished_at"] or run["started_at"], status=run["status"],
                       results=len(results), failed=sum(r["status"] != "ok" for r in results),
                       overflow=sum(bool(r["has_overflow"]) for r in results),
                       contrast_issues=sum(len(r["contrast_issues"]) for r in results),
                       console_errors=sum(len(r["console_errors"]) for r in results))
        cov = svc.uicoverage.summary(p["id"])
        row.update(coverage_total=cov["total"], coverage_approved_pct=cov["approved_pct"],
                   coverage_stale=cov["counts"]["yeniden_gerekli"])
        rows.append(row)
    return {"engine_enabled": svc.uitest.engine_enabled(), "rows": rows}


def gsc(svc: Services) -> dict[str, Any]:
    """Search Console özeti: proje başına son 7 gün ile önceki 7 günün tıklama/gösterim karşılaştırması
    (widget "Performans" sekmesi, Faz 25). Mülk bağlı değilse `connected=False`; hiç senkronlanmamışsa
    `current`/`previous` kural 6 uyarınca None döner (sıfır değil) — bkz. pcc.gsc.compare.site_totals."""
    rows = []
    for p in _projects(svc):
        # Faz 29: elle bağlanmamış ama Google hesabında eşleşen mülk de sayılır (bkz. Indexing.property_for).
        prop = svc.indexing.property_for(p["id"])
        row: dict[str, Any] = {**_base(p), "connected": bool(prop)}
        if prop:
            cmp = compare.compare(svc.db, p["id"], str(prop), end_date=pacific_date(), days=7)
            row.update(property=prop, current=cmp["current"], previous=cmp["previous"])
        rows.append(row)
    return {"engine_enabled": True, "rows": rows}


BUILDERS = {"images": images, "geo": geo, "performance": performance, "security": security, "uitest": uitest,
            "gsc": gsc}
