# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Kapsam hesaplama: KONTROL EDİLMEDİ (hiç çalışmamış) ve ESKİ (güncel strateji sürümüyle değil) sayfalar.

Bir sayfaya strateji atanmış olması "kontrol edildi" anlamına gelmez; `page_rule_status`ta o stratejiye ait
hiç satır yoksa KONTROL EDİLMEDİ, satırlar güncel olmayan bir `strategy_version_id` taşıyorsa ESKİ. Bu asla
"uygun" sayılmaz — proje felsefesi "kontrol edilmedi ama muhtemelen tamamdır" demez.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pcc.strategy.pagetypes import matches, normalize_path

if TYPE_CHECKING:
    from pcc.services import Services


def _resolved_version_id(svc: Services, assignment: dict[str, Any]) -> int | None:
    if assignment["pinned_version_id"]:
        return int(assignment["pinned_version_id"])
    row = svc.db.one("SELECT id FROM strategy_versions WHERE strategy_id=? AND status='active'",
                     (assignment["strategy_id"],))
    return int(row["id"]) if row else None


def _matching_pages(svc: Services, project_id: int, assignment: dict[str, Any]) -> list[dict[str, Any]]:
    pages = svc.db.query("SELECT id, url, page_type FROM pages WHERE project_id=? AND state='ok'", (project_id,))
    out = []
    for p in pages:
        if assignment.get("page_type_key") and p["page_type"] != assignment["page_type_key"]:
            continue
        if assignment.get("url_pattern"):
            path = normalize_path(p["url"])
            if not matches({"patterns": [assignment["url_pattern"]]}, path):
                continue
        out.append(p)
    return out


def project_coverage(svc: Services, project_id: int) -> dict[str, Any]:
    """Proje için strateji başına: toplam uygun sayfa, kontrol edilmemiş, eski sürümle kontrol edilmiş."""
    rows = []
    not_checked_total = outdated_total = 0
    for assignment in svc.strategies.applicable(project_id):
        if not assignment["enabled"]:
            continue
        version_id = _resolved_version_id(svc, assignment)
        if version_id is None:
            continue
        pages = _matching_pages(svc, project_id, assignment)
        if not pages:
            continue
        page_ids = [p["id"] for p in pages]
        marks = ",".join("?" * len(page_ids))
        checked = svc.db.query(
            f"SELECT page_id, strategy_version_id FROM page_rule_status"  # noqa: S608
            f" WHERE strategy_id=? AND page_id IN ({marks})", (assignment["strategy_id"], *page_ids))
        checked_versions: dict[int, set[int]] = {}
        for c in checked:
            checked_versions.setdefault(c["page_id"], set()).add(c["strategy_version_id"])
        not_checked = [p for p in pages if p["id"] not in checked_versions]
        outdated = [p for p in pages if p["id"] in checked_versions and version_id not in checked_versions[p["id"]]]
        not_checked_total += len(not_checked)
        outdated_total += len(outdated)
        if not_checked or outdated:
            rows.append({
                "assignment_id": assignment["id"], "strategy_key": assignment["strategy_key"],
                "strategy_name": assignment["strategy_name"], "page_type_key": assignment.get("page_type_key"),
                "total_pages": len(pages), "not_checked": len(not_checked), "outdated": len(outdated),
                "not_checked_page_ids": [p["id"] for p in not_checked][:50],
                "outdated_page_ids": [p["id"] for p in outdated][:50],
            })
    return {"project_id": project_id, "not_checked_total": not_checked_total, "outdated_total": outdated_total,
            "pending_total": not_checked_total + outdated_total, "strategies": rows}


def queue_summary(svc: Services) -> dict[str, Any]:
    """Kontrol Kuyruğu: tüm projelerden "X varlık kontrol bekliyor" + proje bazlı kırılım."""
    projects = svc.db.query("SELECT id, name FROM projects WHERE status='active' ORDER BY name COLLATE TR")
    out = []
    total = 0
    for p in projects:
        cov = project_coverage(svc, p["id"])
        if cov["pending_total"]:
            out.append({"project_id": p["id"], "project_name": p["name"], **cov})
            total += cov["pending_total"]
    return {"pending_total": total, "projects": out}
