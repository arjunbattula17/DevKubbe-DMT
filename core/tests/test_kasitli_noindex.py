# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 53: noindex olup sitemap'te olmayan sayfa kasıtlı sayılır (UYARI, bulgu önemi "info").

Sitemap'teki noindex sayfa çelişkidir (kritik kalır); sitemap verisi yoksa eski davranış korunur. Var olan bulgu
silinmez: yeni sürüm etkinleşip bulgu taraması çalışınca aynı bulgunun önemi yeniden hesaplanır.
"""

from __future__ import annotations

from pcc.crawl.blobstore import BlobStore
from pcc.findings import model
from pcc.rules import sitedata
from pcc.services import Services
from pcc.timeutil import now_iso

HOST = "ornek.test"

_YAML = """
schema: pcc.strategy/v1
key: test-noindex
name: Test Noindex
version: {version}
category: seo
description: Dizine eklenebilirlik testi
applies_to:
  page_types: [other]
rules:
  - id: SEO-005
    name: Dizine eklenebilir
    category: indexing
    severity: critical
    risk: C
    detector: {{type: indexable, params: {{require_status: 200, deny_noindex: true, respect_robots: false{extra}}}}}
    recommendation: Dizine girmesi gereken sayfa noindex içermemeli.
"""


def _url(path: str) -> str:
    return f"https://{HOST}{path}"


def _page(svc: Services, pid: int, path: str, *, noindex: bool, in_sitemap: bool) -> int:
    blobs = BlobStore(svc.paths.blobs)
    meta = '<meta name="robots" content="noindex, follow">' if noindex else ""
    html = (f'<!doctype html><html lang="tr"><head><title>Umre turu {path}</title>{meta}</head>'
            f"<body><h1>Umre turu</h1></body></html>")
    key = blobs.put("html", html.encode())
    now = now_iso()
    with svc.db.tx() as c:
        cur = c.execute(
            "INSERT INTO pages(project_id, url, path, page_type, state, first_seen_at, last_seen_at,"
            " last_checked_at, last_status, in_sitemap) VALUES (?, ?, ?, 'other', 'ok', ?, ?, ?, 200, ?)",
            (pid, _url(path), path, now, now, now, int(in_sitemap)))
        page_id = int(cur.lastrowid)
        snap = c.execute(
            "INSERT INTO page_snapshots(page_id, fetched_at, status, final_url, content_type, bytes, elapsed_ms,"
            " valid, fields_json, hashes_json, html_blob, extractor_version)"
            " VALUES (?, ?, 200, ?, 'text/html', ?, 10, 1, ?, '{}', ?, 'test')",
            (page_id, now, _url(path), len(html), '{"x_robots": null}', key))
        c.execute("UPDATE pages SET current_snapshot_id=? WHERE id=?", (int(snap.lastrowid), page_id))
    return page_id


def _sitemap_read(svc: Services, pid: int) -> None:
    with svc.db.tx() as c:
        c.execute("INSERT INTO sitemaps(project_id, url, kind, source, fetched_at, status, url_count)"
                  " VALUES (?, ?, 'urlset', 'robots', ?, 200, 2)", (pid, _url("/sitemap.xml"), now_iso()))


def _by_page(svc: Services, pid: int) -> dict[int, dict]:
    return {r["page_id"]: r for r in svc.db.query("SELECT * FROM findings WHERE project_id=?", (pid,))}


def test_effective_severity_yalniz_dusurur() -> None:
    assert model.effective_severity("critical", "info") == "info"
    assert model.effective_severity("critical", None) == "critical"
    assert model.effective_severity("low", "critical") == "low"      # dedektör önemi yükseltemez
    assert model.effective_severity("high", "bilinmeyen") == "high"


def test_kasitli_noindex_site_verisi_ister() -> None:
    on = [{"id": "X", "detector": {"type": "indexable", "params": {"intentional_noindex": True}}}]
    off = [{"id": "X", "detector": {"type": "indexable", "params": {}}}]
    assert sitedata.needs_for(on).sitemap is True
    assert sitedata.needs_for(off).sitemap is False


def test_yeni_surumde_kasitli_noindex_bilgi_duzeyine_iner(svc: Services) -> None:
    pid = svc.projects.create({"name": "Noindex", "primary_domain": HOST})["id"]
    _sitemap_read(svc, pid)
    closed = _page(svc, pid, "/umre-turlari/ramazan", noindex=True, in_sitemap=False)
    clash = _page(svc, pid, "/umre-turlari", noindex=True, in_sitemap=True)
    ok = _page(svc, pid, "/hac", noindex=False, in_sitemap=True)

    svc.strategies.import_text(_YAML.format(version="1.0.0", extra=""), "yaml")
    svc.strategies.activate("test-noindex", "1.0.0")
    svc.strategies.add_assignment("test-noindex", project_id=pid)
    svc.findings.run_project(pid)
    before = _by_page(svc, pid)
    assert set(before) == {closed, clash}
    assert {r["severity"] for r in before.values()} == {"critical"}  # eski davranış: hepsi kritik

    svc.strategies.import_text(_YAML.format(version="1.1.0", extra=", intentional_noindex: true"), "yaml")
    svc.strategies.activate("test-noindex", "1.1.0")
    svc.findings.run_project(pid)
    after = _by_page(svc, pid)
    assert set(after) == {closed, clash}                       # bulgu silinmez, yenisi açılmaz
    assert after[closed]["id"] == before[closed]["id"]
    assert after[closed]["severity"] == "info" and after[closed]["status"] == "open"
    assert after[closed]["message_tr"].startswith("Kasıtlı kapatılmış görünüyor (sitemap'te yok)")
    assert after[closed]["priority_score"] < before[closed]["priority_score"]
    assert after[clash]["severity"] == "critical"
    assert "çelişki" in after[clash]["message_tr"]
    statuses = {r["page_id"]: r["status"] for r in svc.db.query(
        "SELECT page_id, status FROM page_rule_status WHERE project_id=?", (pid,))}
    assert statuses == {closed: "WARN", clash: "FAIL", ok: "PASS"}
    # Aynı küme (kural × sayfa tipi) karışık önemli: küme ve görev örneği en ağır önemi taşır
    clusters = svc.findings.clusters(project_id=pid)
    assert len(clusters) == 1 and clusters[0]["count"] == 2 and clusters[0]["severity"] == "critical"
    preview = svc.tasks.preview_cluster(clusters[0]["cluster_key"], pid)
    assert preview["finding_ids"][0] == after[clash]["id"]


def test_sitemap_verisi_yoksa_kritik_kalir(svc: Services) -> None:
    pid = svc.projects.create({"name": "Sitemapsiz", "primary_domain": HOST})["id"]
    page = _page(svc, pid, "/sehir/mekke", noindex=True, in_sitemap=False)
    svc.strategies.import_text(_YAML.format(version="1.0.0", extra=", intentional_noindex: true"), "yaml")
    svc.strategies.activate("test-noindex", "1.0.0")
    svc.strategies.add_assignment("test-noindex", project_id=pid)
    svc.findings.run_project(pid)
    row = _by_page(svc, pid)[page]
    assert row["severity"] == "critical"  # kasıtlı olduğu ölçülemedi: "bilgi" gösterilmez (kural 6)
    assert "sitemap verisi yok" in row["message_tr"]
