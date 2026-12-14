# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Felaket dedektörleri ve site alarmları.

Açık alarm tekildir: aynı sorun (proje + tür + hedef) her taramada yeniden bildirilmez; düzelince kapanır ve
"düzeldi" bildirimi gider. Dedektörler yalnızca kesin kanıt varsa açar; değerlendirme yapılamadıysa (ör. tarama
yarıda kaldı) mevcut alarma dokunmaz.

Tarama sonrası dedektörler:
- robots_blocks_all  : robots.txt siteyi Googlebot'a kapatıyor (Disallow: /)          — kritik
- robots_unavailable : robots.txt 5xx/429/ulaşılamıyor (Google taramayı durdurur)       — hata
- home_down          : ana sayfa kaldırıldı ya da hata veriyor                           — kritik
- home_noindex       : ana sayfada noindex (meta ya da X-Robots-Tag)                     — kritik
- indexed_lost       : GSC'de dizinde olan sayfalar artık 404/410 ya da noindex          — kritik
- error_spike        : taranan sayfaların %5'inden fazlası sunucu hatası                 — hata
- sitemap_invalid    : sitemap katı XML olarak okunamıyor (Google okuyamaz)             — hata
- bot_challenge      : bot koruması taramayı engelledi                                  — uyarı
"""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, Any

from pcc.rules.urls import normalize
from pcc.timeutil import now_iso

if TYPE_CHECKING:
    from pcc.crawl.runner import ProjectRun
    from pcc.services import Services

log = logging.getLogger("pcc.crawl.alerts")

_NOTIFY_SEVERITY = {"critical": "critical", "error": "error", "warning": "warning"}


class SiteAlerts:
    def __init__(self, svc: Services) -> None:
        self.svc = svc

    def open(self, project_id: int, kind: str, severity: str, title_tr: str, *, target: str = "",
             detail_tr: str | None = None, details: dict[str, Any] | None = None) -> bool:
        """Alarm açar ya da açık alarmı günceller. Yeni açıldıysa True (bildirim gönderilir)."""
        now = now_iso()
        with self.svc.db.tx() as c:
            row = c.execute("SELECT id FROM site_alerts WHERE project_id=? AND kind=? AND target=? AND resolved_at IS"
                            " NULL", (project_id, kind, target)).fetchone()
            if row:
                c.execute("UPDATE site_alerts SET last_seen_at=?, severity=?, title_tr=?, detail_tr=?, details_json=?"
                          " WHERE id=?", (now, severity, title_tr, detail_tr,
                                          json.dumps(details or {}, ensure_ascii=False), row[0]))
                return False
            c.execute("INSERT INTO site_alerts(project_id, kind, target, severity, title_tr, detail_tr, details_json,"
                      " opened_at, last_seen_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                      (project_id, kind, target, severity, title_tr, detail_tr,
                       json.dumps(details or {}, ensure_ascii=False), now, now))
        name = self.svc.db.scalar("SELECT name FROM projects WHERE id=?", (project_id,)) or "?"
        self.svc.notifications.create("site.alert", f"{name}: {title_tr}", severity=_NOTIFY_SEVERITY[severity],
                                      body_tr=detail_tr, project_id=project_id, entity_type="site_alert")
        self.svc.audit.record("site.alert.open", f"{name}: {title_tr}", actor_type="system", project_id=project_id,
                              entity_type="site_alert", entity_id=kind, details={"target": target, **(details or {})})
        self.svc.bus.publish("alert.changed", {"project_id": project_id, "kind": kind, "open": True})
        return True

    def resolve(self, project_id: int, kind: str, target: str | None = None) -> int:
        """Açık alarmları kapatır (hedef verilmezse o türdeki tümü). Kapanan sayısını döndürür."""
        sql = "SELECT id, title_tr, target FROM site_alerts WHERE project_id=? AND kind=? AND resolved_at IS NULL"
        params: list[Any] = [project_id, kind]
        if target is not None:
            sql += " AND target=?"
            params.append(target)
        rows = self.svc.db.query(sql, params)
        if not rows:
            return 0
        now = now_iso()
        with self.svc.db.tx() as c:
            for r in rows:
                c.execute("UPDATE site_alerts SET resolved_at=? WHERE id=?", (now, r["id"]))
        name = self.svc.db.scalar("SELECT name FROM projects WHERE id=?", (project_id,)) or "?"
        for r in rows:
            self.svc.notifications.create("site.alert.resolved", f"Alarm kapandı — {name}: {r['title_tr']}",
                                          severity="success", project_id=project_id, entity_type="site_alert")
        self.svc.bus.publish("alert.changed", {"project_id": project_id, "kind": kind, "open": False})
        return len(rows)

    def list(self, *, project_id: int | None = None, open_only: bool = True, limit: int = 200) -> list[dict[str, Any]]:
        where, params = [], []
        if project_id:
            where.append("a.project_id=?")
            params.append(project_id)
        if open_only:
            where.append("a.resolved_at IS NULL")
        sql = ("SELECT a.*, p.name AS project_name FROM site_alerts a JOIN projects p ON p.id=a.project_id"  # noqa: S608
               + (" WHERE " + " AND ".join(where) if where else "")
               + " ORDER BY CASE a.severity WHEN 'critical' THEN 0 WHEN 'error' THEN 1 ELSE 2 END, a.opened_at DESC"
               " LIMIT ?")
        rows = self.svc.db.query(sql, (*params, max(1, min(limit, 1000))))
        for r in rows:
            r["details"] = json.loads(r.pop("details_json"))
        return rows


def is_noindex(value: str | None) -> bool:
    return bool(value and ("noindex" in value.lower() or "none" in value.lower().split(",")))


def evaluate_after_crawl(svc: Services, p: ProjectRun, *, run_id: int | None, complete: bool,
                         full: bool = True) -> None:
    """full=False: yalnızca belirli sayfalar kontrol edildi (deploy sonrası, elle). Sitemap okunmadığı ve örnek
    küçük olduğu için sitemap ve hata oranı alarmları bu koşuda ne açılır ne kapanır (sahte "düzeldi" olmasın)."""
    alerts = SiteAlerts(svc)
    db = svc.db
    if p.robots_status is not None:
        status = p.robots_status
        if status == 0 or status >= 500 or status == 429:
            alerts.open(p.id, "robots_unavailable", "error", "robots.txt alınamıyor",
                        detail_tr=f"Durum: {status or p.robots_error}. Google bu durumda siteyi taramayı durdurabilir.")
        else:
            alerts.resolve(p.id, "robots_unavailable")
        if p.robots is not None and p.robots.mode == "parsed":
            if p.robots.blocks_all("googlebot"):
                alerts.open(p.id, "robots_blocks_all", "critical", "robots.txt tüm siteyi Google'a kapatıyor",
                            detail_tr="robots.txt'de Googlebot için 'Disallow: /' var; site dizinden düşebilir.")
            else:
                alerts.resolve(p.id, "robots_blocks_all")

    home = db.one("SELECT p.*, s.fields_json FROM pages p LEFT JOIN page_snapshots s ON s.id=p.current_snapshot_id"
                  " WHERE p.project_id=? AND p.url=?", (p.id, normalize(p.home_url)))
    if home and home["last_checked_at"]:
        last = home["last_status"] or 0
        if home["state"] == "removed" or last == 0 or last >= 500:
            alerts.open(p.id, "home_down", "critical", "Ana sayfa açılmıyor",
                        detail_tr=f"Son yanıt: {last or home['last_error']}", details={"url": home["url"]})
        elif home["state"] == "ok":
            alerts.resolve(p.id, "home_down")
        fields = json.loads(home["fields_json"]) if home["fields_json"] else {}
        if home["state"] == "ok" and (is_noindex(fields.get("robots")) or is_noindex(fields.get("x_robots"))):
            alerts.open(p.id, "home_noindex", "critical", "Ana sayfada noindex var",
                        detail_tr="Ana sayfa Google'a 'dizine ekleme' diyor (meta robots ya da X-Robots-Tag).")
        elif home["state"] == "ok":
            alerts.resolve(p.id, "home_noindex")

    indexed = [u for u, verdict in p.gsc_urls.items() if verdict == "PASS"]
    if indexed:
        lost = []
        for chunk_start in range(0, len(indexed), 500):
            chunk = indexed[chunk_start:chunk_start + 500]
            marks = ",".join("?" * len(chunk))
            for r in db.query(
                    f"SELECT p.url, p.state, p.last_status, s.fields_json FROM pages p LEFT JOIN page_snapshots s"  # noqa: S608
                    f" ON s.id=p.current_snapshot_id WHERE p.project_id=? AND p.url IN ({marks})", (p.id, *chunk)):
                fields = json.loads(r["fields_json"]) if r["fields_json"] else {}
                if r["state"] == "removed" or (r["state"] == "ok" and (is_noindex(fields.get("robots"))
                                                                     or is_noindex(fields.get("x_robots")))):
                    lost.append({"url": r["url"], "state": r["state"], "status": r["last_status"]})
        if lost:
            alerts.open(p.id, "indexed_lost", "critical", f"Dizindeki {len(lost)} sayfa kaybolabilir",
                        detail_tr="GSC'ye göre dizinde olan sayfalar artık 404/410 dönüyor ya da noindex taşıyor.",
                        details={"count": len(lost), "examples": lost[:20]})
        elif complete:
            alerts.resolve(p.id, "indexed_lost")

    if not full:
        return
    fetched = p.stats["fetched"]
    errors = p.stats["error"]
    if fetched >= 20 and errors / fetched > 0.05:
        alerts.open(p.id, "error_spike", "error", f"Taranan sayfaların %{round(100 * errors / fetched)}'i hata verdi",
                    detail_tr=f"{errors}/{fetched} sayfa 5xx ya da zaman aşımı döndü.",
                    details={"errors": errors, "fetched": fetched})
    elif fetched >= 20:
        alerts.resolve(p.id, "error_spike")

    checked = {s["url"] for s in p.sitemaps}
    for s in p.sitemaps:
        errs = [i for i in s["issues"] if i["severity"] == "error"]
        if s["status"] and 200 <= s["status"] < 300 and not s["strict_ok"] and errs:
            first = errs[0]
            where = f" (satır {first['line']}, sütun {first['column']})" if first.get("line") else ""
            alerts.open(p.id, "sitemap_invalid", "error", "Sitemap Google tarafından okunamaz",
                        target=s["url"], detail_tr=f"{first['message_tr']}{where}",
                        details={"url": s["url"], "excerpt": first.get("excerpt")})
        elif s["status"] and 200 <= s["status"] < 300:
            alerts.resolve(p.id, "sitemap_invalid", s["url"])
    for open_alert in alerts.list(project_id=p.id):
        if open_alert["kind"] == "sitemap_invalid" and open_alert["target"] not in checked and complete:
            alerts.resolve(p.id, "sitemap_invalid", open_alert["target"])

    if p.challenges:
        alerts.open(p.id, "bot_challenge", "warning", "Bot koruması taramayı engelledi",
                    detail_tr="Cloudflare gibi bir koruma DevKubbe'ye doğrulama sayfası gösterdi; bu sayfalar "
                              "değerlendirilmedi. Gerekirse DevKubbe için bir izin kuralı tanımlanabilir.",
                    details={"count": p.challenges})
    elif complete and p.stats["ok"]:
        alerts.resolve(p.id, "bot_challenge")
