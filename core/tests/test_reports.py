# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Raporlar (Faz 16): proje bazlı CSV/JSON/Excel/PDF rapor üretimi.

Yeni dış ağ isteği yoktur — rapor, diğer fazların servislerinin zaten döndürdüğü veri üzerinde
toplanır. PDF, gerçek Playwright/Chromium bağımlılığı eklenene kadar sabit kapalıdır
(REAL_PDF_RENDER_ENABLED=False); bu test PDF'in o bağımlılığı gerçekten çalıştırmadığını,
yalnızca açık bir hata verdiğini doğrular."""

from __future__ import annotations

import json
import zipfile
from io import BytesIO

import pytest

from pcc.crawl.blobstore import BlobStore
from pcc.reports.pdf import DisabledPdfRenderer, FakePdfRenderer, PdfError
from pcc.reports.service import ReportsError
from pcc.services import Services
from pcc.timeutil import now_iso

HOST = "ornek.test"

_YAML = """
schema: pcc.strategy/v1
key: test-rapor
name: Test Rapor Stratejisi
version: 1.0.0
category: seo
description: Test stratejisi
applies_to:
  page_types: [blog_article]
rules:
  - id: TEST-001
    name: Title uzunluk testi
    category: seo
    severity: high
    risk: A
    detector:
      {type: text_length, params: {source: title, unit: chars, pass: [10, 65], warn: [5, 80], on_missing: FAIL}}
    recommendation: Title ekleyin.
"""


def _project(svc: Services) -> int:
    return svc.projects.create({"name": "Örnek Proje", "primary_domain": HOST})["id"]


def _add_page_and_finding(svc: Services, project_id: int) -> int:
    svc.strategies.import_text(_YAML, "yaml")
    svc.strategies.activate("test-rapor", "1.0.0")
    svc.strategies.add_assignment("test-rapor", project_id=project_id)
    blobs = BlobStore(svc.paths.blobs)
    html = '<!doctype html><html lang="tr"><head><title>Kısa</title></head><body><h1>Kısa</h1></body></html>'
    html_key = blobs.put("html", html.encode())
    url = f"https://{HOST}/kisa-sayfa"
    now = now_iso()
    with svc.db.tx() as c:
        cur = c.execute(
            "INSERT INTO pages(project_id, url, path, page_type, state, first_seen_at, last_seen_at,"
            " last_checked_at, last_status) VALUES (?, ?, '/kisa-sayfa', 'blog_article', 'ok', ?, ?, ?, 200)",
            (project_id, url, now, now, now))
        page_id = int(cur.lastrowid)
        cur2 = c.execute(
            "INSERT INTO page_snapshots(page_id, fetched_at, status, final_url, content_type, bytes, elapsed_ms,"
            " valid, fields_json, hashes_json, html_blob, extractor_version)"
            " VALUES (?, ?, 200, ?, 'text/html', ?, 10, 1, '{}', '{}', ?, 'test')",
            (page_id, now, url, len(html), html_key))
        snap_id = int(cur2.lastrowid)
        c.execute("UPDATE pages SET current_snapshot_id=? WHERE id=?", (snap_id, page_id))
    svc.findings.run_project(project_id)
    finding = svc.db.one("SELECT * FROM findings WHERE project_id=?", (project_id,))
    svc.tasks.create_from_finding(finding["id"], action_channel="manual")
    return page_id


# --- veri yoksa "ölçülmedi" ---------------------------------------------------------------------


def test_empty_project_sections_marked_unavailable(svc: Services) -> None:
    pid = _project(svc)
    data = svc.reports.generate(pid, "json")
    parsed = json.loads(data["data"])
    for key in ("tarama", "bulgular", "gorevler", "gsc", "gorseller", "performans", "guvenlik", "geo", "etki"):
        section = parsed["bolumler"][key]
        assert section["available"] is False
        assert section["reason_tr"]
    # Üçgenleme (sitemap) her zaman hesaplanabilir (dört kategori de sıfır olabilir, bu veri eksikliği değildir).
    assert parsed["bolumler"]["sitemap"]["available"] is True


def test_no_misleading_zero_for_unmeasured_performance(svc: Services) -> None:
    """Performans ölçülmediyse '0 ms' gibi yanıltıcı bir sayı değil, açık 'ölçülmedi' nedeni döner."""
    pid = _project(svc)
    data = svc.reports.generate(pid, "json")
    perf = json.loads(data["data"])["bolumler"]["performans"]
    assert perf["available"] is False
    assert "kapalı" in perf["reason_tr"] or "yapılmadı" in perf["reason_tr"]


# --- verisi olan bölümler -----------------------------------------------------------------------


def test_findings_and_tasks_sections_populated(svc: Services) -> None:
    pid = _project(svc)
    _add_page_and_finding(svc, pid)
    data = svc.reports.generate(pid, "json")
    parsed = json.loads(data["data"])
    bulgular = parsed["bolumler"]["bulgular"]
    assert bulgular["available"] is True
    assert bulgular["acik_toplam"] == 1
    gorevler = parsed["bolumler"]["gorevler"]
    assert gorevler["available"] is True
    assert gorevler["toplam"] == 1


# --- biçimler -------------------------------------------------------------------------------------


def test_csv_format(svc: Services) -> None:
    pid = _project(svc)
    _add_page_and_finding(svc, pid)
    result = svc.reports.generate(pid, "csv")
    assert result["content_type"] == "text/csv"
    assert result["filename"].endswith(".csv")
    text = result["data"].decode("utf-8-sig")
    assert text.splitlines()[0] == "bolum,anahtar,deger"
    assert "Bulgular" in text


def test_excel_format_is_valid_zip(svc: Services) -> None:
    pid = _project(svc)
    _add_page_and_finding(svc, pid)
    result = svc.reports.generate(pid, "excel")
    assert result["content_type"].endswith("spreadsheetml.sheet")
    assert result["filename"].endswith(".xlsx")
    with zipfile.ZipFile(BytesIO(result["data"])) as zf:
        names = zf.namelist()
    assert "[Content_Types].xml" in names


def test_json_roundtrip(svc: Services) -> None:
    pid = _project(svc)
    result = svc.reports.generate(pid, "json")
    parsed = json.loads(result["data"])
    assert parsed["proje"]["ad"] == "Örnek Proje"
    assert "bolumler" in parsed


def test_invalid_format_rejected(svc: Services) -> None:
    pid = _project(svc)
    with pytest.raises(ReportsError):
        svc.reports.generate(pid, "docx")


# --- PDF: gerçek Playwright/Chromium bu sürümde kapalı --------------------------------------------


def test_pdf_disabled_by_default(svc: Services) -> None:
    assert isinstance(svc.pdf_renderer, DisabledPdfRenderer)
    pid = _project(svc)
    with pytest.raises(ReportsError, match="PDF raporu bu sürümde kapalı"):
        svc.reports.generate(pid, "pdf")


def test_pdf_renders_locally_generated_html_when_enabled(svc: Services) -> None:
    """Gerçek (disabled olmayan) bir renderer takılırsa, PDF üretimi yalnızca yerel HTML'i işler;
    hiçbir dış ağ çağrısı/gerçek tarayıcı burada kullanılmaz (FakePdfRenderer sahte baytlar döner)."""
    fake = FakePdfRenderer()
    svc.pdf_renderer = fake
    pid = _project(svc)
    result = svc.reports.generate(pid, "pdf")
    assert result["content_type"] == "application/pdf"
    assert result["data"].startswith(b"%PDF")
    assert len(fake.calls) == 1
    assert "<html" in fake.calls[0]


def test_disabled_pdf_renderer_error_message() -> None:
    with pytest.raises(PdfError, match="bu sürümde kapalı"):
        DisabledPdfRenderer().render("<html></html>")


# --- denetim kaydı ----------------------------------------------------------------------------


def test_report_generation_is_audited(svc: Services) -> None:
    pid = _project(svc)
    svc.reports.generate(pid, "json")
    entries = svc.audit.list(project_id=pid, action_prefix="report.generate")
    assert len(entries) == 1
    assert entries[0]["details"]["format"] == "json"
