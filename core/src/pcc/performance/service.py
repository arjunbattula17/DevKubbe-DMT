# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Performans servisi: temsilci sayfa seçimi, ölçüm (bu sürümde kapalı) ve geçmiş.

Temsilci sayfalar: her sayfa tipinden en az bir örnek + Search Console trafiği (Faz 8, gsc_page_daily)
en yüksek ek sayfalar. Bu modül hiçbir üçüncü tarafa istek atmaz; `measure_due` varsayılan olarak
`DisabledPsiClient` kullanır ve PerformanceError fırlatır (bkz. pcc.performance.client.REAL_PSI_ENABLED).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pcc.performance.client import default_client
from pcc.performance.model import DEVICES, REPRESENTATIVE_LIMIT, SOURCE, TRAFFIC_TOP_N, TRAFFIC_WINDOW_DAYS
from pcc.timeutil import now_iso

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext
    from pcc.services import Services


class Performance:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self.db = svc.db

    def representative_pages(self, project_id: int) -> list[dict[str, Any]]:
        self.svc.projects.get(project_id)
        by_type = self.db.query(
            "SELECT id, url, page_type, MIN(id) AS pid FROM pages WHERE project_id=? AND state='ok'"
            " AND page_type IS NOT NULL GROUP BY page_type ORDER BY page_type LIMIT ?",
            (project_id, REPRESENTATIVE_LIMIT))
        picked_urls = {r["url"] for r in by_type}
        traffic = self.db.query(
            "SELECT g.page AS url, p.page_type AS page_type, sum(g.clicks) AS clicks"
            " FROM gsc_page_daily g JOIN pages p ON p.project_id=g.project_id AND p.url=g.page"
            " WHERE g.project_id=? AND g.date >= date('now', ?) GROUP BY g.page ORDER BY clicks DESC LIMIT ?",
            (project_id, f"-{TRAFFIC_WINDOW_DAYS} days", TRAFFIC_TOP_N + len(picked_urls)))
        out = [{"url": r["url"], "page_type": r["page_type"]} for r in by_type]
        for r in traffic:
            if r["url"] not in picked_urls and len(out) < REPRESENTATIVE_LIMIT + TRAFFIC_TOP_N:
                out.append({"url": r["url"], "page_type": r["page_type"]})
                picked_urls.add(r["url"])
        return out

    def measure_due(self, project_id: int, *, ctx: JobContext | None = None, client: Any = None) -> dict[str, Any]:
        self.svc.projects.get(project_id)
        pages = self.representative_pages(project_id)
        http_client = client or default_client()
        measured = failed = 0
        for i, page in enumerate(pages):
            for device in DEVICES:
                if ctx is not None:
                    ctx.check_cancel()
                    ctx.progress((i + 1) / max(len(pages), 1), f"{page['url']} ({device})")
                try:
                    result = http_client.measure(page["url"], device)
                except Exception as exc:
                    self.svc.audit.record(
                        "performance.measure.failed", f"Ölçüm başarısız: {page['url']} ({device}): {exc}",
                        actor_type="system", actor="performance", project_id=project_id)
                    failed += 1
                    continue
                self._store(project_id, page["url"], page["page_type"], device, result)
                measured += 1
        return {"project_id": project_id, "measured": measured, "failed": failed, "pages": len(pages)}

    def _store(self, project_id: int, url: str, page_type: str | None, device: str, result: dict[str, Any]) -> None:
        now = now_iso()
        with self.db.tx() as c:
            c.execute(
                "INSERT INTO performance_measurements(project_id, url, page_type, device, source, lcp_ms, inp_ms,"
                " cls, page_bytes, image_bytes, measured_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (project_id, url, page_type, device, SOURCE, result.get("lcp_ms"), result.get("inp_ms"),
                 result.get("cls"), result.get("page_bytes"), result.get("image_bytes"), now, now))

    def summary(self, project_id: int) -> dict[str, Any]:
        self.svc.projects.get(project_id)
        pages = self.representative_pages(project_id)
        items = []
        for page in pages:
            row = self.db.one(
                "SELECT * FROM performance_measurements WHERE project_id=? AND url=? AND device='mobile'"
                " ORDER BY measured_at DESC LIMIT 1", (project_id, page["url"]))
            items.append({"url": page["url"], "page_type": page["page_type"],
                         "measured": row is not None, "latest": row})
        return {"project_id": project_id, "pages": items}

    def history(self, project_id: int, *, url: str | None = None, device: str | None = None,
               limit: int = 200) -> dict[str, Any]:
        self.svc.projects.get(project_id)
        where = "project_id=?"
        params: list[Any] = [project_id]
        if url:
            where += " AND url=?"
            params.append(url)
        if device:
            where += " AND device=?"
            params.append(device)
        rows = self.db.query(
            f"SELECT * FROM performance_measurements WHERE {where} ORDER BY measured_at DESC LIMIT ?",  # noqa: S608
            (*params, limit))
        return {"project_id": project_id, "items": rows}
