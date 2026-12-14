# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Proje bazlı tam rapor için veri toplama.

Yeni ağ isteği yapmaz; her bölüm, ilgili fazın (4/5/6/8/9/10/11/12/13/15) zaten ürettiği veriyi
okur. Bir bölümün verisi yoksa (örn. GSC mülkü bağlı değil, henüz hiç tarama/tarama sonucu yok)
bölüm "available": False ve "reason_tr" ile işaretlenir — asla sessizce 0/boş gösterilmez
(değişmez kural #6).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pcc.gsc.service import GscServiceError
from pcc.timeutil import now_iso

if TYPE_CHECKING:
    from pcc.services import Services


def _ok(data: dict[str, Any]) -> dict[str, Any]:
    return {"available": True, **data}


def _unavailable(reason_tr: str) -> dict[str, Any]:
    return {"available": False, "reason_tr": reason_tr}


def _tarama(svc: Services, project_id: int) -> dict[str, Any]:
    rows = svc.db.query(
        "SELECT state, count(*) AS n FROM pages WHERE project_id=? GROUP BY state", (project_id,))
    by_state = {r["state"]: r["n"] for r in rows}
    total = sum(by_state.values())
    if total == 0:
        return _unavailable("Bu proje için henüz taranmış bir sayfa yok")
    return _ok({"toplam_sayfa": total, "durum_dagilimi": by_state})


def _bulgular(svc: Services, project_id: int) -> dict[str, Any]:
    items = svc.findings.list(project_id=project_id, limit=500)
    if not items:
        return _unavailable("Bu proje için açık bulgu yok ya da hiç bulgu taraması yapılmadı")
    by_severity: dict[str, int] = {}
    for f in items:
        by_severity[f["severity"]] = by_severity.get(f["severity"], 0) + 1
    sample = [{"rule_key": f["rule_key"], "severity_tr": f.get("severity_tr", f["severity"]),
              "message_tr": f["message_tr"], "page_url": f.get("page_url")} for f in items[:20]]
    return _ok({"acik_toplam": len(items), "onem_dagilimi": by_severity, "ornekler": sample,
               "not_tr": "Yalnızca açık (kapanmamış) bulgular sayılır; en fazla 20 örnek listelenir."})


def _gorevler(svc: Services, project_id: int) -> dict[str, Any]:
    items = svc.tasks.list(project_id=project_id, limit=1000)
    if not items:
        return _unavailable("Bu proje için henüz görev oluşturulmadı")
    by_status: dict[str, int] = {}
    for t in items:
        by_status[t["status"]] = by_status.get(t["status"], 0) + 1
    sample = [{"title_tr": t["title_tr"], "status_tr": t["status_tr"], "category": t.get("category"),
              "created_at": t["created_at"]} for t in items[:20]]
    return _ok({"toplam": len(items), "durum_dagilimi": by_status, "ornekler": sample,
               "not_tr": "En fazla 20 örnek listelenir."})


def _gsc(svc: Services, project_id: int) -> dict[str, Any]:
    try:
        comparison = svc.gsc.comparison(project_id)
        quota = svc.gsc.quota_status(project_id)
    except GscServiceError as exc:
        return _unavailable(str(exc))
    opportunities = svc.gsc.list_opportunities(project_id, status="open")
    return _ok({"karsilastirma": comparison, "kota": quota, "acik_firsat_sayisi": len(opportunities)})


def _sitemap(svc: Services, project_id: int) -> dict[str, Any]:
    tri = svc.sitemaps.triangulation(project_id)
    if not any(c["count"] for c in tri["categories"]):
        return _ok({"kategoriler": tri["categories"], "not_tr": "Dört üçgenleme kategorisinde de uyumsuzluk yok"})
    return _ok({"kategoriler": tri["categories"]})


def _gorseller(svc: Services, project_id: int) -> dict[str, Any]:
    summary = svc.images.summary(project_id)
    if not summary.get("total"):
        return _unavailable("Bu proje için henüz indirilmiş/kataloglanmış görsel yok")
    return _ok(summary)


def _performans(svc: Services, project_id: int) -> dict[str, Any]:
    summary = svc.performance.summary(project_id)
    measured = [p for p in summary.get("pages", []) if p.get("measured")]
    if not measured:
        return _unavailable("Bu proje için henüz performans ölçümü yapılmadı (PSI/CrUX bu sürümde kapalı)")
    return _ok(summary)


def _guvenlik(svc: Services, project_id: int) -> dict[str, Any]:
    latest = svc.security.latest(project_id)
    if latest is None:
        return _unavailable("Bu proje için henüz güvenlik taraması yapılmadı")
    return _ok({"son_tarama": latest})


def _geo(svc: Services, project_id: int) -> dict[str, Any]:
    latest = svc.geo.latest(project_id)
    if latest is None:
        return _unavailable("Bu proje için henüz GEO taraması yapılmadı")
    log_summary = svc.geo.log_summary(project_id)
    return _ok({"son_tarama": latest, "bot_log_ozeti": log_summary})


def _etki(svc: Services, project_id: int) -> dict[str, Any]:
    measurable = svc.impact.measurable_tasks(project_id)
    if not measurable:
        return _unavailable("Ölçülebilir (tamamlanmış ve 28 günlük pencereye uygun) görev yok")
    return _ok({"olculebilir_gorev_sayisi": len(measurable),
               "not_tr": "Dil her zaman değişiklik sonrasıdır; nedensellik iddiası yoktur."})


_SECTIONS: tuple[tuple[str, Any], ...] = (
    ("tarama", _tarama),
    ("bulgular", _bulgular),
    ("gorevler", _gorevler),
    ("gsc", _gsc),
    ("sitemap", _sitemap),
    ("gorseller", _gorseller),
    ("performans", _performans),
    ("guvenlik", _guvenlik),
    ("geo", _geo),
    ("etki", _etki),
)


def collect(svc: Services, project_id: int) -> dict[str, Any]:
    project = svc.projects.get(project_id)
    sections: dict[str, Any] = {}
    for key, fn in _SECTIONS:
        try:
            sections[key] = fn(svc, project_id)
        except Exception as exc:  # bir bölümün hatası tüm raporu düşürmemeli
            sections[key] = _unavailable(f"Bu bölüm hesaplanırken hata oluştu: {exc}")
    return {
        "proje": {"id": project["id"], "ad": project["name"], "alan_adi": project.get("primary_domain"),
                  "durum": project["status"], "etiketler": project["tags"]},
        "olusturulma_zamani": now_iso(),
        "bolumler": sections,
    }
