# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Tarayıcı uç noktaları: sayfa envanteri, sayfa ayrıntısı ve geçmişi, değişiklik akışı, tarama koşuları,
sitemap/robots, site alarmları, uptime ve git izleme."""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from pcc.crawl import change_detail as change_detail_mod
from pcc.crawl import github
from pcc.crawl.alerts import SiteAlerts
from pcc.crawl.blobstore import BlobStore
from pcc.crawl.overdue import crawl_freshness
from pcc.services import Services
from pcc.sitemaps.service import SITEMAP_CANDIDATE_SQL
from pcc.team import access
from pcc.timeutil import TR_TZ, iso, parse_iso, utcnow

router = APIRouter(prefix="/api")
_SORTS = {"url": "p.url", "checked": "p.last_checked_at DESC", "changed": "p.last_changed_at DESC",
          "inlinks": "p.inlinks", "status": "p.last_status DESC"}
# Son anlamlı sürümde meta robots ya da X-Robots-Tag "noindex" diyor mu (bilinçli olarak dizine kapalı sayfa)?
_NOINDEX_SQL = ("(lower(coalesce(json_extract(s.fields_json, '$.robots'), '')) LIKE '%noindex%'"
                " OR lower(coalesce(json_extract(s.fields_json, '$.x_robots'), '')) LIKE '%noindex%')")


def svc_of(request: Request) -> Services:
    return request.app.state.svc


def _project(svc: Services, project_id: int) -> dict[str, Any]:
    row = svc.db.one("SELECT id, name FROM projects WHERE id=?", (project_id,))
    if row is None:
        raise HTTPException(404, "Proje bulunamadı")
    return row


def _fields(raw: str | None) -> dict[str, Any]:
    return json.loads(raw) if raw else {}


# --- sayfa envanteri ---------------------------------------------------------------------------------------
@router.get("/projects/{project_id}/pages")
def pages(request: Request, project_id: int, state: str | None = None, page_type: str | None = None,
          q: str | None = Query(None, max_length=200), flag: str | None = None,
          sort: Literal["url", "checked", "changed", "inlinks", "status"] = "url",
          limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)) -> dict[str, Any]:
    svc = svc_of(request)
    _project(svc, project_id)
    where, params = ["p.project_id=?"], [project_id]
    if state:
        where.append("p.state=?")
        params.append(state)
    if page_type:
        where.append("p.page_type=?")
        params.append(page_type)
    if q:
        where.append("p.url LIKE ?")
        params.append(f"%{q}%")
    flags = {"not_in_sitemap": f"p.in_sitemap=0 AND p.state='ok' AND {SITEMAP_CANDIDATE_SQL}",
             "orphan": "p.inlinks=0 AND p.state='ok'",
             "in_gsc_not_sitemap": "p.in_gsc=1 AND p.in_sitemap=0",
             "error": "p.state<>'excluded' AND (p.last_status>=400 OR p.last_status=0)",
             "noindex": f"p.state='ok' AND {_NOINDEX_SQL}"}
    if flag in flags:
        where.append(f"({flags[flag]})")
    cond = " AND ".join(where)
    total = int(svc.db.scalar(f"SELECT count(*) FROM pages p LEFT JOIN page_snapshots s"  # noqa: S608
                              f" ON s.id=p.current_snapshot_id WHERE {cond}", params) or 0)
    rows = svc.db.query(
        f"SELECT p.id, p.url, p.path, p.page_type, p.state, p.last_status, p.in_sitemap, p.in_gsc, p.inlinks,"  # noqa: S608
        f" p.depth, p.last_checked_at, p.last_changed_at, p.excluded_reason, p.last_error, s.fields_json"
        f" FROM pages p LEFT JOIN page_snapshots s ON s.id=p.current_snapshot_id WHERE {cond}"
        f" ORDER BY {_SORTS[sort]}, p.id LIMIT ? OFFSET ?", (*params, limit, offset))
    for r in rows:
        f = _fields(r.pop("fields_json"))
        r["title"] = f.get("title")
        r["word_count"] = f.get("word_count")
        r["noindex"] = "noindex" in f"{f.get('robots') or ''} {f.get('x_robots') or ''}".lower()
    # Süzgeç sayaçları birbirine göre süzülür: durum sayıları seçili sayfa tipi içinde (Blog sekmesi yalnız
    # yazıları sayar), tip sayıları seçili durum içinde. `project_total` projenin hiç taranmadığını ayırt eder.
    own: tuple[str, tuple[Any, ...]] = ("project_id=?", (project_id,))
    type_cond, type_params = ("project_id=? AND page_type=?", (project_id, page_type)) if page_type else own
    state_cond, state_params = ("project_id=? AND state=?", (project_id, state)) if state else own
    states = {r["state"]: r["n"] for r in svc.db.query(
        f"SELECT state, count(*) AS n FROM pages WHERE {type_cond} GROUP BY state", type_params)}  # noqa: S608
    types = {r["page_type"] or "": r["n"] for r in svc.db.query(
        f"SELECT page_type, count(*) AS n FROM pages WHERE {state_cond} GROUP BY page_type", state_params)}  # noqa: S608
    project_total = int(svc.db.scalar("SELECT count(*) FROM pages WHERE project_id=?", (project_id,)) or 0)
    return {"total": total, "items": rows, "states": states, "types": types, "project_total": project_total}


@router.get("/pages/{page_id}")
def page_detail(request: Request, page_id: int) -> dict[str, Any]:
    svc = svc_of(request)
    page = svc.db.one("SELECT p.*, pr.name AS project_name FROM pages p JOIN projects pr ON pr.id=p.project_id"
                      " WHERE p.id=?", (page_id,))
    if page is None or not access.can_see(svc.db, page["project_id"]):
        raise HTTPException(404, "Sayfa bulunamadı")
    page["sources"] = json.loads(page.pop("sources_json"))
    snapshots = svc.db.query(
        "SELECT id, run_id, fetched_at, status, final_url, content_type, bytes, elapsed_ms, valid, fields_json,"
        " html_blob IS NOT NULL AS has_html, text_blob IS NOT NULL AS has_text FROM page_snapshots WHERE page_id=?"
        " ORDER BY id DESC LIMIT 20", (page_id,))
    for s in snapshots:
        s["fields"] = _fields(s.pop("fields_json"))
    changes = svc.db.query("SELECT * FROM page_changes WHERE page_id=? ORDER BY id DESC LIMIT 50", (page_id,))
    for c in changes:
        c["fields"] = json.loads(c.pop("fields_json"))
    outlinks = svc.db.query("SELECT l.target_url, l.internal, l.in_content, l.nofollow, l.anchor, t.state AS"
                            " target_state, t.last_status AS target_status FROM links l LEFT JOIN pages t ON"
                            " t.id=l.target_page_id WHERE l.source_page_id=? ORDER BY l.internal DESC, l.id LIMIT 300",
                            (page_id,))
    inlinks = svc.db.query("SELECT s.id, s.url, l.anchor, l.in_content FROM links l JOIN pages s ON"
                           " s.id=l.source_page_id WHERE l.target_page_id=? AND l.internal=1 ORDER BY s.url LIMIT 300",
                           (page_id,))
    # Listeler 300'de kesilir; arayüz başlıkta gerçek toplamı ve "ilk N / toplam" notunu göstersin (aynı koşullar).
    outlinks_total = int(svc.db.scalar("SELECT count(*) FROM links WHERE source_page_id=?", (page_id,)) or 0)
    inlinks_total = int(svc.db.scalar("SELECT count(*) FROM links l JOIN pages s ON s.id=l.source_page_id"
                                      " WHERE l.target_page_id=? AND l.internal=1", (page_id,)) or 0)
    images = svc.db.query("SELECT i.url, u.alt, u.role FROM image_usages u JOIN images i ON i.id=u.image_id"
                          " WHERE u.page_id=? ORDER BY u.role, i.url", (page_id,))
    return {"page": page, "snapshots": snapshots, "changes": changes, "outlinks": outlinks, "inlinks": inlinks,
            "outlinks_total": outlinks_total, "inlinks_total": inlinks_total, "images": images}


@router.get("/pages/{page_id}/snapshots/{snapshot_id}/{kind}", response_class=PlainTextResponse)
def snapshot_blob(request: Request, page_id: int, snapshot_id: int, kind: Literal["html", "text"]) -> str:
    """Ham HTML ya da ana metin (değişiklik karşılaştırması için). Düz metin olarak döner; tarayıcıda çalıştırılmaz."""
    svc = svc_of(request)
    row = svc.db.one("SELECT s.html_blob, s.text_blob, p.project_id FROM page_snapshots s JOIN pages p"
                     " ON p.id=s.page_id WHERE s.id=? AND s.page_id=?", (snapshot_id, page_id))
    if row is None or not access.can_see(svc.db, row["project_id"]):
        raise HTTPException(404, "Anlık görüntü bulunamadı")
    key = row["html_blob" if kind == "html" else "text_blob"]
    text = BlobStore(svc.paths.blobs).get_text(kind, key)
    if text is None:
        raise HTTPException(404, "Bu sürümün içeriği saklanmıyor (eski sürümler temizlenir)")
    return text


# --- değişiklikler ve koşular ---------------------------------------------------------------------------------
@router.get("/changes")
def changes(request: Request, project_id: int | None = None, kind: str | None = None, important: bool | None = None,
            limit: int = Query(100, ge=1, le=500), before_id: int | None = None) -> list[dict[str, Any]]:
    svc = svc_of(request)
    where, params = [], []
    if project_id:
        where.append("c.project_id=?")
        params.append(project_id)
    if kind:
        where.append("c.kind=?")
        params.append(kind)
    if important is not None:
        where.append("c.important=?")
        params.append(1 if important else 0)
    if before_id:
        where.append("c.id<?")
        params.append(before_id)
    visible, ids = access.project_filter("c.project_id", access.visible_projects(svc.db), allow_null=False)
    if visible:
        where.append(visible)
        params.extend(ids)
    cond = (" WHERE " + " AND ".join(where)) if where else ""
    rows = svc.db.query(
        f"SELECT c.*, p.url, p.path, p.page_type, pr.name AS project_name FROM page_changes c JOIN pages p"  # noqa: S608
        f" ON p.id=c.page_id JOIN projects pr ON pr.id=c.project_id{cond} ORDER BY c.id DESC LIMIT ?", (*params, limit))
    for r in rows:
        r["fields"] = json.loads(r.pop("fields_json"))
    return rows


_CHANGE_KINDS = ("new", "changed", "removed", "returned", "redirected")


@router.get("/changes/summary")
def changes_summary(request: Request, project_id: int | None = None, important: bool | None = None,
                    days: int = Query(7, ge=1, le=90)) -> dict[str, Any]:
    """Son `days` günün değişiklik sayıları türe göre. Hiç taranmamış kapsamda sayılar ölçülmedi (`None`) döner;
    ilk tarama temel çizgi olduğundan değişiklik yokluğu ancak taranmış sayfada 0 sayılır (kural 6)."""
    svc = svc_of(request)
    since = iso(utcnow() - timedelta(days=days))
    where, params = ["c.detected_at>=?"], [since]
    page_where, page_params = ["last_checked_at IS NOT NULL"], []
    if project_id:
        where.append("c.project_id=?")
        params.append(project_id)
        page_where.append("project_id=?")
        page_params.append(project_id)
    if important is not None:
        where.append("c.important=?")
        params.append(1 if important else 0)
    allowed = access.visible_projects(svc.db)
    visible, ids = access.project_filter("c.project_id", allowed, allow_null=False)
    if visible:
        where.append(visible)
        params.extend(ids)
        page_cond, page_ids = access.project_filter("project_id", allowed, allow_null=False)
        page_where.append(page_cond)
        page_params.extend(page_ids)
    measured = bool(svc.db.scalar(f"SELECT 1 FROM pages WHERE {' AND '.join(page_where)} LIMIT 1",  # noqa: S608
                                  tuple(page_params)))
    rows = svc.db.query(f"SELECT c.kind, count(*) AS n FROM page_changes c WHERE {' AND '.join(where)}"  # noqa: S608
                        " GROUP BY c.kind", tuple(params))
    found = {r["kind"]: int(r["n"]) for r in rows}
    counts = {k: (found.get(k, 0) if measured else None) for k in _CHANGE_KINDS}
    return {"measured": measured, "days": days, "since": since, "counts": counts,
            "total": sum(found.values()) if measured else None}


@router.get("/changes/{change_id}")
def change_detail(request: Request, change_id: int) -> dict[str, Any]:
    """Tek değişiklik: değişen alanların önceki ve sonraki anlık görüntüdeki değerleri (bkz. crawl/change_detail)."""
    svc = svc_of(request)
    row = svc.db.one("SELECT c.*, p.url, p.path, p.page_type, p.state AS page_state, pr.name AS project_name"
                     " FROM page_changes c JOIN pages p ON p.id=c.page_id JOIN projects pr ON pr.id=c.project_id"
                     " WHERE c.id=?", (change_id,))
    if row is None or not access.can_see(svc.db, row["project_id"]):
        raise HTTPException(404, "Değişiklik bulunamadı")
    row["fields"] = json.loads(row.pop("fields_json"))
    return change_detail_mod.build(svc.db, BlobStore(svc.paths.blobs), row)


@router.get("/crawl/runs")
def runs(request: Request, project_id: int | None = None, limit: int = Query(30, ge=1, le=200)) -> list[dict[str, Any]]:
    svc = svc_of(request)
    allowed = access.visible_projects(svc.db)
    rows = svc.db.query("SELECT * FROM crawl_runs ORDER BY id DESC LIMIT ?",
                        (limit if not project_id and allowed is None else 200,))
    out = []
    for r in rows:
        ids = json.loads(r.pop("project_ids_json"))
        if project_id and project_id not in ids:
            continue
        stats = json.loads(r.pop("stats_json"))
        projects = stats.get("projects", {})
        if allowed is not None:  # Faz 42: koşu yalnız görünen projeleriyle gösterilir
            ids = [i for i in ids if i in allowed]
            if not ids:
                continue
            projects = {k: v for k, v in projects.items() if _int_or_none(k) in allowed}
        r["project_ids"] = ids
        r["pages_done"] = stats.get("pages_done")
        r["pages_total"] = stats.get("pages_total")
        r["remaining"] = stats.get("remaining")
        r["important_changes"] = sum(p["stats"].get("important_changes", 0) for p in projects.values())
        r["errors"] = sum(p["stats"].get("error", 0) for p in projects.values())
        r["duration_s"] = stats.get("duration_s")
        out.append(r)
        if len(out) >= limit:
            break
    return out


@router.get("/crawl/runs/{run_id}")
def run_detail(request: Request, run_id: int) -> dict[str, Any]:
    svc = svc_of(request)
    row = svc.db.one("SELECT * FROM crawl_runs WHERE id=?", (run_id,))
    if row is None:
        raise HTTPException(404, "Tarama bulunamadı")
    row["project_ids"] = json.loads(row.pop("project_ids_json"))
    row["stats"] = json.loads(row.pop("stats_json"))
    allowed = access.visible_projects(svc.db)
    if allowed is not None:  # Faz 42: üyesi olunmayan projelerin istatistiği gösterilmez
        row["project_ids"] = [i for i in row["project_ids"] if i in allowed]
        if not row["project_ids"]:
            raise HTTPException(404, "Tarama bulunamadı")
        if isinstance(row["stats"].get("projects"), dict):
            row["stats"]["projects"] = {k: v for k, v in row["stats"]["projects"].items()
                                        if _int_or_none(k) in allowed}
    return row


def _int_or_none(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


class CrawlRequest(BaseModel):
    mode: Literal["full", "pages"] = "full"
    urls: list[str] = Field(default_factory=list, max_length=2000)


@router.post("/projects/{project_id}/crawl", status_code=202)
def start_crawl(request: Request, project_id: int, body: CrawlRequest) -> dict[str, Any]:
    svc = svc_of(request)
    p = _project(svc, project_id)
    if body.mode == "pages":
        if not body.urls:
            raise HTTPException(400, "Kontrol edilecek adres verilmedi")
        job_id, created = svc.queue.enqueue("crawl.pages", project_id=project_id,
                                            payload={"project_id": project_id, "urls": body.urls,
                                                     "reason_tr": "Elle sayfa kontrolü"},
                                            title_tr=f"{p['name']}: {len(body.urls)} sayfa kontrolü")
    else:
        job_id, created = svc.queue.enqueue("crawl.project", project_id=project_id, payload={"project_id": project_id},
                                            dedupe_key=f"crawl.project:{project_id}",
                                            title_tr=f"{p['name']}: proje taraması")
    svc.audit.record("crawl.start", f"Tarama başlatıldı: {p['name']} ({body.mode})", actor_type="user",
                     actor="kullanici", project_id=project_id, entity_type="project", entity_id=project_id,
                     details={"mode": body.mode, "urls": len(body.urls), "job_id": job_id})
    return {"job_id": job_id, "created": created}


class NightlyRequest(BaseModel):
    confirm: bool = False


@router.post("/crawl/nightly/run", status_code=202)
def run_nightly_now(request: Request, body: NightlyRequest) -> dict[str, Any]:
    """Tüm projelerin taramasını şimdi başlatır (gece penceresi beklenmez). Sunuculara yük bindirir: onay ister."""
    if not body.confirm:
        raise HTTPException(400, "Tüm sitelerin taraması sunuculara yük bindirir; onaylayarak başlatın")
    svc = svc_of(request)
    job_id, created = svc.queue.enqueue("crawl.nightly", payload={"force": True}, dedupe_key="crawl.nightly:now",
                                        title_tr="Tüm projelerin taraması (elle)")
    svc.audit.record("crawl.nightly.manual", "Tüm projelerin taraması elle başlatıldı", actor_type="user",
                     actor="kullanici", risk="B", details={"job_id": job_id})
    return {"job_id": job_id, "created": created}


# --- sitemap, robots, alarmlar, uptime, git ------------------------------------------------------------------
@router.get("/projects/{project_id}/sitemaps")
def sitemaps(request: Request, project_id: int) -> list[dict[str, Any]]:
    svc = svc_of(request)
    rows = svc.db.query("SELECT * FROM sitemaps WHERE project_id=? ORDER BY parent_id IS NOT NULL, url", (project_id,))
    for r in rows:
        r["errors"] = json.loads(r.pop("errors_json"))
    return rows


@router.get("/projects/{project_id}/robots")
def robots(request: Request, project_id: int) -> dict[str, Any]:
    svc = svc_of(request)
    rows = svc.db.query("SELECT id, host, fetched_at, status, sha256, body, sitemaps_json, blocks_all, error FROM"
                        " robots_snapshots WHERE project_id=? ORDER BY id DESC LIMIT 10", (project_id,))
    for r in rows:
        r["sitemaps"] = json.loads(r.pop("sitemaps_json"))
    return {"latest": rows[0] if rows else None, "history": [{k: v for k, v in r.items() if k != "body"}
                                                             for r in rows]}


@router.get("/alerts")
def alerts(request: Request, project_id: int | None = None, open_only: bool = True,
           limit: int = Query(200, ge=1, le=1000)) -> list[dict[str, Any]]:
    svc = svc_of(request)
    allowed = access.visible_projects(svc.db)
    if allowed is None:
        return SiteAlerts(svc).list(project_id=project_id, open_only=open_only, limit=limit)
    if project_id and project_id not in allowed:
        return []
    # Faz 42: yalnız görünen projelerin alarmları (sınır süzmeden sonra uygulanır)
    rows = SiteAlerts(svc).list(project_id=project_id, open_only=open_only, limit=1000)
    return [r for r in rows if r["project_id"] in allowed][:limit]


@router.get("/uptime")
def uptime(request: Request, project_id: int | None = None, hours: int = Query(24, ge=1, le=720)) -> dict[str, Any]:
    svc = svc_of(request)
    since = iso(utcnow() - timedelta(hours=hours))
    where, params = "checked_at>=?", [since]
    if project_id:
        where += " AND project_id=?"
        params.append(project_id)
    allowed = access.visible_projects(svc.db)
    member, member_ids = access.project_filter("project_id", allowed, allow_null=False)
    if member:  # Faz 42: yalnız görünen projeler
        where += f" AND {member}"
        params.extend(member_ids)
    summary = svc.db.query(
        f"SELECT u.project_id, p.name, count(*) AS checks, sum(u.ok) AS ok, avg(u.elapsed_ms) AS avg_ms,"  # noqa: S608
        f" max(u.checked_at) AS last_at FROM uptime_checks u JOIN projects p ON p.id=u.project_id WHERE {where}"
        f" GROUP BY u.project_id ORDER BY p.name COLLATE TR", params)
    for s in summary:
        s["uptime"] = round(s["ok"] / s["checks"], 4) if s["checks"] else None
        s["avg_ms"] = int(s["avg_ms"]) if s["avg_ms"] is not None else None
        s["last"] = svc.db.one("SELECT status, ok, elapsed_ms, error FROM uptime_checks WHERE project_id=? ORDER BY"
                               " id DESC LIMIT 1", (s["project_id"],))
    series = svc.db.query(f"SELECT project_id, checked_at, status, ok, elapsed_ms FROM uptime_checks WHERE {where}"  # noqa: S608
                          " ORDER BY id DESC LIMIT 2000", params) if project_id else []
    tls = (svc.db.query("SELECT * FROM tls_status WHERE project_id=?", (project_id,)) if project_id
           else svc.db.query("SELECT * FROM tls_status"))
    if allowed is not None:
        tls = [t for t in tls if t["project_id"] in allowed]
    return {"summary": summary, "series": series[::-1], "tls": tls}


@router.get("/projects/{project_id}/repo")
def repo(request: Request, project_id: int) -> dict[str, Any]:
    svc = svc_of(request)
    mirror = svc.db.one("SELECT * FROM repo_mirrors WHERE project_id=?", (project_id,))
    commits = svc.db.query(
        "SELECT c.id, c.sha, c.parent_sha, c.committed_at, c.author, c.subject, c.files_json, c.detected_at,"
        " c.recheck_json, c.user_id, c.pusher_login, c.attribution, c.task_ids_json, u.username,"
        " u.display_name AS user_display FROM repo_commits c LEFT JOIN users u ON u.id=c.user_id"
        " WHERE c.project_id=? ORDER BY c.id DESC LIMIT 30", (project_id,))
    for c in commits:
        c["files"] = json.loads(c.pop("files_json"))
        c["recheck"] = json.loads(c.pop("recheck_json"))
        c["task_ids"] = json.loads(c.pop("task_ids_json"))
    return {"mirror": mirror, "commits": commits, "watching": svc.registry.has("git.watch")}


@router.get("/git/recent")
def git_recent(request: Request, limit: int = Query(8, ge=1, le=50)) -> dict[str, Any]:
    """Ana sayfa: git izlemenin tüm projelerde gördüğü son commitler (yalnız kişinin görebildiği projeler).
    `watching` false ise izleme hiç çalışmıyor; boş liste "commit yok" değil "izlenmiyor" demektir (kural 6)."""
    svc = svc_of(request)
    visible, ids = access.project_filter("c.project_id", access.visible_projects(svc.db), allow_null=False)
    cond = f" WHERE {visible}" if visible else ""
    rows = svc.db.query(
        "SELECT c.project_id, p.name AS project_name, c.sha, c.committed_at, c.detected_at, c.author, c.subject,"  # noqa: S608
        " c.pusher_login, u.username, u.display_name AS user_display FROM repo_commits c"
        f" JOIN projects p ON p.id=c.project_id LEFT JOIN users u ON u.id=c.user_id{cond}"
        " ORDER BY c.id DESC LIMIT ?", (*ids, limit))
    mirrors = svc.db.one("SELECT COUNT(*) AS n FROM repo_mirrors")
    return {"commits": rows, "watching": svc.registry.has("git.watch"), "repos": mirrors["n"] if mirrors else 0}


class GitHubTokenIn(BaseModel):
    token: str = Field(min_length=20, max_length=300)


def _github_status(svc: Services) -> dict[str, Any]:
    cred = next((c for c in svc.credentials.list() if c["label"] == github.LABEL), None)
    mirrors = svc.db.query("SELECT last_error, snapshot_error FROM repo_mirrors")
    return {"configured": cred is not None, "usable": bool(cred and cred["usable"]),
            "updated_at": (cred["rotated_at"] or cred["created_at"]) if cred else None,
            "last_used_at": cred["last_used_at"] if cred else None,
            "watching": svc.registry.has("git.watch"), "server": svc.cfg.server,
            "repos": len(mirrors), "repo_errors": sum(1 for m in mirrors if m["last_error"]),
            "snapshot_errors": sum(1 for m in mirrors if m["snapshot_error"])}


@router.get("/git/github")
def github_status(request: Request) -> dict[str, Any]:
    """GitHub okuma belirteci durumu (belirteç asla döndürülmez)."""
    return _github_status(svc_of(request))


@router.put("/git/github")
def github_set(request: Request, body: GitHubTokenIn) -> dict[str, Any]:
    svc = svc_of(request)
    tok = body.token.strip()
    if not github.valid_token(tok):
        raise HTTPException(400, "Bu bir GitHub belirteci gibi görünmüyor (github_pat_… ya da ghp_… ile başlamalı)")
    try:
        rate = github.check_token(tok)
    except github.GitHubError as exc:
        raise HTTPException(400, str(exc)) from exc
    svc.credentials.put(github.LABEL, github.KIND, tok, {"amac": "git izleme (salt-okunur)"})
    svc.audit.record("github.token_set", "GitHub okuma belirteci kaydedildi", actor_type="user", actor="kullanici",
                     entity_type="credential", entity_id=github.LABEL)
    return {**_github_status(svc), "rate": rate}


@router.delete("/git/github")
def github_delete(request: Request) -> dict[str, Any]:
    svc = svc_of(request)
    if svc.credentials.delete(github.LABEL):
        svc.audit.record("github.token_delete", "GitHub okuma belirteci silindi", actor_type="user",
                         actor="kullanici", entity_type="credential", entity_id=github.LABEL)
    return _github_status(svc)


@router.post("/git/github/test")
def github_test(request: Request) -> dict[str, Any]:
    svc = svc_of(request)
    tok = github.token(svc)
    if tok is None:
        raise HTTPException(400, "GitHub okuma belirteci kayıtlı değil")
    try:
        return {"ok": True, "rate": github.check_token(tok)}
    except github.GitHubError as exc:
        return {"ok": False, "error": str(exc)}


@router.get("/crawl/overview")
def overview(request: Request) -> dict[str, Any]:
    """Genel Bakış: sayfa sayıları, son tarama, sonraki gece taraması, açık alarmlar, son 7 günün değişiklikleri."""
    svc = svc_of(request)
    db = svc.db
    # Faz 42: sayılar yalnız görünen projelerden (kısıt yoksa koşul "1" — eski sorgunun aynısı)
    member, mids = access.project_filter("project_id", access.visible_projects(db), allow_null=False)
    own = member or "1"
    p_member, p_mids = access.project_filter("p.id", access.visible_projects(db), allow_null=False)
    totals = db.one("SELECT count(*) AS pages, coalesce(sum(state='ok'), 0) AS ok, coalesce(sum(state='removed'), 0)"  # noqa: S608
                    " AS removed, coalesce(sum(state='redirect'), 0) AS redirects, coalesce(sum(page_type="
                    f"'blog_article' AND state='ok'), 0) AS blog FROM pages WHERE {own}", mids) or {}
    checked = int(db.scalar(f"SELECT count(*) FROM pages WHERE last_checked_at IS NOT NULL AND {own}",  # noqa: S608
                            mids) or 0)
    last = db.one("SELECT id, kind, status, started_at, finished_at, note_tr FROM crawl_runs ORDER BY id DESC LIMIT 1")
    nxt = db.scalar("SELECT next_run_at FROM schedules WHERE key='crawl.nightly' AND enabled=1")
    week = iso(utcnow() - timedelta(days=7))
    alerts = db.query(f"SELECT severity, count(*) AS n FROM site_alerts WHERE resolved_at IS NULL AND {own}"  # noqa: S608
                      " GROUP BY severity", mids)
    per_project = db.query(
        "SELECT p.id, p.name, count(pg.id) AS pages, coalesce(sum(pg.state='ok'), 0) AS ok,"  # noqa: S608
        " coalesce(sum(pg.page_type='blog_article' AND pg.state='ok'), 0) AS blog,"
        " (SELECT count(*) FROM site_alerts a WHERE a.project_id=p.id AND a.resolved_at IS NULL) AS open_alerts,"
        " (SELECT count(*) FROM page_changes c WHERE c.project_id=p.id AND c.important=1 AND c.detected_at>=?)"
        " AS changes_7d FROM projects p LEFT JOIN pages pg ON pg.project_id=p.id WHERE p.status='active'"
        f" AND {p_member or '1'} GROUP BY p.id ORDER BY p.name COLLATE TR", (week, *p_mids))
    return {
        "measured": checked > 0,
        "totals": totals,
        "checked": checked,
        "last_run": last,
        "next_nightly": nxt,
        "next_nightly_tr": parse_iso(nxt).astimezone(TR_TZ).strftime("%d.%m %H:%M") if nxt else None,
        "alerts": {r["severity"]: r["n"] for r in alerts},
        "changes_7d": int(db.scalar(f"SELECT count(*) FROM page_changes WHERE important=1 AND detected_at>=?"  # noqa: S608
                                    f" AND {own}", (week, *mids)) or 0),
        "projects": per_project,
        "freshness": crawl_freshness(db, nightly_enabled=bool(svc.settings.get("crawl.enabled"))),
    }
