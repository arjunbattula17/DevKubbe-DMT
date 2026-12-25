# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 10: Görsel Merkezi — ölçü/biçim çıkarımı, filtreler, indirme (yalnızca sahte site, gerçek ağ yok)."""

from __future__ import annotations

import struct
from typing import Any

import httpx2
import pytest

from pcc.crawl.polite import Budgets
from pcc.images import service as images_service
from pcc.images.probe import probe
from pcc.services import Services
from pcc.timeutil import now_iso

HOST = "www.gorsel.test"
BASE = f"https://{HOST}"
_counter = [0]


@pytest.fixture(autouse=True)
def _no_real_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(images_service, "shared_budgets", lambda settings: Budgets(min_interval_ms=0))


def make_project(svc: Services) -> int:
    _counter[0] += 1
    return svc.projects.create({"name": f"Görsel {_counter[0]}", "primary_domain": f"gorsel{_counter[0]}.com",
                                "connections": []})["id"]


def add_page(svc: Services, pid: int, url: str = "https://ornek.com/sayfa") -> int:
    now = now_iso()
    with svc.db.tx() as c:
        cur = c.execute(
            "INSERT INTO pages(project_id, url, path, sources_json, first_seen_at, last_seen_at, state)"
            " VALUES (?, ?, '/sayfa', '[]', ?, ?, 'ok')", (pid, url, now, now))
        return int(cur.lastrowid)


def add_image(svc: Services, pid: int, url: str, *, page_id: int | None = None, alt: str | None = "alt",
             role: str = "content", **extra: Any) -> int:
    now = now_iso()
    cols = ", ".join(extra.keys())
    placeholders = ", ".join("?" * len(extra))
    with svc.db.tx() as c:
        cur = c.execute(
            f"INSERT INTO images(project_id, url, first_seen_at, last_seen_at{', ' + cols if cols else ''})"
            f" VALUES (?, ?, ?, ?{', ' + placeholders if placeholders else ''})",
            (pid, url, now, now, *extra.values()))
        image_id = int(cur.lastrowid)
        if page_id is not None:
            c.execute("INSERT INTO image_usages(image_id, page_id, alt, role) VALUES (?, ?, ?, ?)",
                      (image_id, page_id, alt, role))
    return image_id


def minimal_png(w: int = 10, h: int = 20) -> bytes:
    sig = b"\x89PNG\r\n\x1a\n"
    ihdr_data = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    ihdr = struct.pack(">I", len(ihdr_data)) + b"IHDR" + ihdr_data + struct.pack(">I", 0)
    iend = struct.pack(">I", 0) + b"IEND" + struct.pack(">I", 0)
    return sig + ihdr + iend


def minimal_gif(w: int = 5, h: int = 7) -> bytes:
    return b"GIF89a" + struct.pack("<HH", w, h) + b"\x00" * 3


# --- probe() birim testleri ------------------------------------------------------------------------------


def test_probe_png_dimensions() -> None:
    info = probe(minimal_png(640, 480))
    assert info.format == "png" and info.width == 640 and info.height == 480


def test_probe_gif_dimensions() -> None:
    info = probe(minimal_gif(100, 50))
    assert info.format == "gif" and info.width == 100 and info.height == 50


def test_probe_svg_viewbox() -> None:
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 150"><rect/></svg>'
    info = probe(svg)
    assert info.format == "svg" and info.width == 300 and info.height == 150


def test_probe_unknown_falls_back_to_content_type() -> None:
    info = probe(b"not-an-image-at-all", content_type="image/avif")
    assert info.format == "avif" and info.width is None


def test_probe_webp_vp8x() -> None:
    canvas_w, canvas_h = 99, 199
    chunk = (b"VP8X" + struct.pack("<I", 10) + bytes([0]) + b"\x00\x00\x00"
            + (canvas_w - 1).to_bytes(3, "little") + (canvas_h - 1).to_bytes(3, "little"))
    data = b"RIFF" + struct.pack("<I", len(chunk) + 4) + b"WEBP" + chunk
    info = probe(data)
    assert info.format == "webp" and info.width == canvas_w and info.height == canvas_h


# --- filtreler --------------------------------------------------------------------------------------------


def test_missing_alt_filter(svc: Services) -> None:
    pid = make_project(svc)
    page_id = add_page(svc, pid)
    add_image(svc, pid, "https://ornek.com/a.png", page_id=page_id, alt="")
    add_image(svc, pid, "https://ornek.com/b.png", page_id=page_id, alt="bir alt metni")
    result = svc.images.list(pid, filter_kind="missing_alt")
    urls = {i["url"] for i in result["items"]}
    assert urls == {"https://ornek.com/a.png"}


def test_orphan_filter(svc: Services) -> None:
    pid = make_project(svc)
    page_id = add_page(svc, pid)
    add_image(svc, pid, "https://ornek.com/kullanilan.png", page_id=page_id)
    add_image(svc, pid, "https://ornek.com/yetim.png")  # hiçbir sayfadan kullanılmıyor
    result = svc.images.list(pid, filter_kind="orphan")
    urls = {i["url"] for i in result["items"]}
    assert urls == {"https://ornek.com/yetim.png"}


def test_duplicate_filter_groups_by_hash(svc: Services) -> None:
    pid = make_project(svc)
    page_id = add_page(svc, pid)
    add_image(svc, pid, "https://ornek.com/a.png", page_id=page_id, sha256="abc123")
    add_image(svc, pid, "https://ornek.com/b.png", page_id=page_id, sha256="abc123")
    add_image(svc, pid, "https://ornek.com/tekil.png", page_id=page_id, sha256="farkli")
    result = svc.images.list(pid, filter_kind="duplicate")
    assert len(result["groups"]) == 1
    assert result["groups"][0]["count"] == 2
    assert {i["url"] for i in result["groups"][0]["images"]} == {"https://ornek.com/a.png", "https://ornek.com/b.png"}


def test_large_and_wrong_format_filters(svc: Services) -> None:
    pid = make_project(svc)
    page_id = add_page(svc, pid)
    add_image(svc, pid, "https://ornek.com/buyuk-png.png", page_id=page_id, format="png", bytes=400_000)
    add_image(svc, pid, "https://ornek.com/kucuk-webp.webp", page_id=page_id, format="webp", bytes=400_000)
    add_image(svc, pid, "https://ornek.com/kucuk-png.png", page_id=page_id, format="png", bytes=10_000)

    large = {i["url"] for i in svc.images.list(pid, filter_kind="large")["items"]}
    assert large == {"https://ornek.com/buyuk-png.png", "https://ornek.com/kucuk-webp.webp"}

    wrong_format = {i["url"] for i in svc.images.list(pid, filter_kind="wrong_format")["items"]}
    assert wrong_format == {"https://ornek.com/buyuk-png.png"}  # webp hariç; küçük png hariç


def test_missing_filter_needs_fetch_attempt(svc: Services) -> None:
    pid = make_project(svc)
    page_id = add_page(svc, pid)
    add_image(svc, pid, "https://ornek.com/henuz.png", page_id=page_id)  # hiç denenmedi: eksik sayılmaz
    add_image(svc, pid, "https://ornek.com/basarisiz.png", page_id=page_id, last_fetched_at=now_iso(), last_status=404)
    add_image(svc, pid, "https://ornek.com/basarili.png", page_id=page_id, last_fetched_at=now_iso(), last_status=200)
    missing = {i["url"] for i in svc.images.list(pid, filter_kind="missing")["items"]}
    assert missing == {"https://ornek.com/basarisiz.png"}


def test_unused_images_are_not_counted_as_problems(svc: Services) -> None:
    """Artık hiçbir sayfada geçmeyen eski adres yalnız "Kullanılmayan"dadır; büyük/eksik/kopya/biçim sayılmaz."""
    pid = make_project(svc)
    page_id = add_page(svc, pid)
    add_image(svc, pid, "http://ornek.com/eski.jpg", format="jpeg", bytes=900_000, sha256="ayni",
              last_fetched_at=now_iso(), last_status=404)
    add_image(svc, pid, "https://ornek.com/yeni.webp", page_id=page_id, format="webp", bytes=50_000, sha256="ayni")
    by_kind = {f["kind"]: f["count"] for f in svc.images.summary(pid)["filters"]}
    assert by_kind["orphan"] == 1
    assert by_kind["large"] == 0 and by_kind["wrong_format"] == 0
    assert by_kind["missing"] == 0 and by_kind["duplicate"] == 0


def test_og_only_image_gets_no_format_suggestion(svc: Services) -> None:
    pid = make_project(svc)
    page_id = add_page(svc, pid)
    add_image(svc, pid, "https://ornek.com/og?title=Baslik", page_id=page_id, role="og", alt=None,
              format="png", bytes=200_000)
    add_image(svc, pid, "https://ornek.com/kapak.jpg", page_id=page_id, format="jpeg", bytes=200_000)
    wrong_format = {i["url"] for i in svc.images.list(pid, filter_kind="wrong_format")["items"]}
    assert wrong_format == {"https://ornek.com/kapak.jpg"}


def test_optimizer_served_image_is_not_large_or_wrong_format(svc: Services) -> None:
    """Sayfada /_next/image ile sunulan görselde ziyaretçiye küçültülmüş dosya gider; kaynak bayt sorun değildir.
    Aynı dosya og:image ise sosyal ağ ham dosyayı indirir: "büyük" sayılır, biçim önerisi almaz."""
    pid = make_project(svc)
    page_id = add_page(svc, pid)
    optimized = add_image(svc, pid, "https://ornek.com/opt.jpg", page_id=page_id, format="jpeg", bytes=400_000)
    raw = add_image(svc, pid, "https://ornek.com/ham.jpg", page_id=page_id, format="jpeg", bytes=400_000)
    og = add_image(svc, pid, "https://ornek.com/kapak.jpg", page_id=page_id, format="jpeg", bytes=400_000)
    other = add_page(svc, pid, "https://ornek.com/diger")
    with svc.db.tx() as c:
        c.execute("UPDATE image_usages SET optimized=1 WHERE image_id IN (?, ?)", (optimized, og))
        c.execute("INSERT INTO image_usages(image_id, page_id, alt, role) VALUES (?, ?, NULL, 'og')", (og, other))
    large = {i["id"] for i in svc.images.list(pid, filter_kind="large")["items"]}
    wrong = {i["id"] for i in svc.images.list(pid, filter_kind="wrong_format")["items"]}
    assert large == {raw, og}
    assert wrong == {raw}


def test_same_file_with_cache_query_or_other_scheme_is_not_duplicate(svc: Services) -> None:
    pid = make_project(svc)
    page_id = add_page(svc, pid)
    add_image(svc, pid, "https://ornek.com/opengraph-image.jpg", page_id=page_id, role="og", sha256="og")
    add_image(svc, pid, "https://ornek.com/opengraph-image.jpg?v=1abc", page_id=page_id, role="og", sha256="og")
    add_image(svc, pid, "http://ornek.com/opengraph-image.jpg", page_id=page_id, role="og", sha256="og")
    # Uzantısız yolda sorgu farklı kaynağı gösterir: bunlar gerçek kopyadır.
    add_image(svc, pid, "https://ornek.com/api/img-proxy?url=a.jpg", page_id=page_id, sha256="proxy")
    add_image(svc, pid, "https://ornek.com/api/img-proxy?url=b.jpg", page_id=page_id, sha256="proxy",
              last_fetched_at=now_iso(), last_status=200)
    groups = svc.images.list(pid, filter_kind="duplicate")["groups"]
    assert [g["sha256"] for g in groups] == ["proxy"]
    by_kind = {f["kind"]: f["count"] for f in svc.images.summary(pid)["filters"]}
    assert by_kind["duplicate"] == 2


def test_missing_og_filter_is_page_level(svc: Services) -> None:
    pid = make_project(svc)
    with_og = add_page(svc, pid, "https://ornek.com/og-var")
    without_og = add_page(svc, pid, "https://ornek.com/og-yok")
    add_image(svc, pid, "https://ornek.com/kapak.jpg", page_id=with_og, role="og", alt=None)
    result = svc.images.list(pid, filter_kind="missing_og")
    page_ids = {p["id"] for p in result["pages"]}
    assert page_ids == {without_og}


def test_summary_counts_match_filters(svc: Services) -> None:
    pid = make_project(svc)
    add_image(svc, pid, "https://ornek.com/yetim.png")
    summary = svc.images.summary(pid)
    by_kind = {f["kind"]: f["count"] for f in summary["filters"]}
    assert summary["total"] == 1
    assert by_kind["orphan"] == 1


# --- indirme (sahte site, gerçek ağ yok) ------------------------------------------------------------------


class ImageSite:
    def __init__(self) -> None:
        self.requests: list[str] = []

    def handler(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request.url.path)
        if request.url.path == "/var-olan.png":
            return httpx2.Response(200, headers={"content-type": "image/png"}, content=minimal_png(32, 16))
        return httpx2.Response(404, headers={"content-type": "text/html"}, content=b"yok")


def test_fetch_due_downloads_and_probes_real_site_images_only_via_mock(svc: Services) -> None:
    pid = make_project(svc)
    with svc.db.tx() as c:
        c.execute("UPDATE projects SET primary_domain=? WHERE id=?", (HOST, pid))
    ok_id = add_image(svc, pid, f"{BASE}/var-olan.png")
    missing_id = add_image(svc, pid, f"{BASE}/yok.png")

    site = ImageSite()
    client = httpx2.Client(transport=httpx2.MockTransport(site.handler))
    result = svc.images.fetch_due(pid, client=client, trusted_hosts=frozenset({HOST}))

    assert result["fetched"] == 1 and result["failed"] == 1

    ok_row = svc.db.one("SELECT * FROM images WHERE id=?", (ok_id,))
    assert ok_row["width"] == 32 and ok_row["height"] == 16 and ok_row["format"] == "png"
    assert ok_row["bytes"] and ok_row["sha256"] and ok_row["last_status"] == 200

    missing_row = svc.db.one("SELECT * FROM images WHERE id=?", (missing_id,))
    assert missing_row["last_status"] == 404 and missing_row["sha256"] is None

    # yalnızca izlenen projenin kendi herkese açık görsellerine istek atıldı — başka hedefe gidilmedi.
    assert set(site.requests) == {"/var-olan.png", "/yok.png"}


def test_fetch_due_prefers_never_fetched_in_use_images(svc: Services) -> None:
    """Gece taraması last_seen_at'ı yeniler; sınır dolunca hep aynı görseller indirilip yenilerine sıra gelmemesin."""
    pid = make_project(svc)
    with svc.db.tx() as c:
        c.execute("UPDATE projects SET primary_domain=? WHERE id=?", (HOST, pid))
    page_id = add_page(svc, pid)
    old = "2026-01-01T00:00:00.000Z"
    add_image(svc, pid, f"{BASE}/eski-indirilen.png", page_id=page_id, last_fetched_at=old, last_status=200)
    add_image(svc, pid, f"{BASE}/yetim.png")
    add_image(svc, pid, f"{BASE}/hic-indirilmemis.png", page_id=page_id)

    site = ImageSite()
    client = httpx2.Client(transport=httpx2.MockTransport(site.handler))
    svc.images.fetch_due(pid, client=client, trusted_hosts=frozenset({HOST}), limit=1)
    svc.images.fetch_due(pid, client=client, trusted_hosts=frozenset({HOST}), limit=1)
    assert site.requests == ["/hic-indirilmemis.png", "/eski-indirilen.png"]


class EtagSite:
    """ETag'li sahte site: If-None-Match tutarsa 304 (gövdesiz), yoksa 200 + ETag."""

    def __init__(self) -> None:
        self.requests: list[tuple[str, str | None]] = []

    def handler(self, request: httpx2.Request) -> httpx2.Response:
        inm = request.headers.get("if-none-match")
        self.requests.append((request.url.path, inm))
        if request.url.path.endswith(".png"):
            if inm == '"v1"':
                return httpx2.Response(304, headers={"etag": '"v1"'})
            return httpx2.Response(200, headers={"content-type": "image/png", "etag": '"v1"',
                                                 "last-modified": "Mon, 02 Nov 2026 10:00:00 GMT"},
                                   content=minimal_png(32, 16))
        return httpx2.Response(404)


def _ago(**kw: float) -> str:
    from datetime import timedelta

    from pcc.timeutil import iso, utcnow
    return iso(utcnow() - timedelta(**kw))


def test_fetch_due_skips_recent_unchanged_images_and_revalidates_weekly(svc: Services) -> None:
    """Faz 64: gece taraması last_seen_at'ı yenilese de dün indirilen görsel yeniden indirilmez; 7 günden eski olan
    koşullu istekle (If-None-Match) denetlenir, 304'te ölçü/hash korunur; kullanılmayan eski görsel denetlenmez."""
    pid = make_project(svc)
    with svc.db.tx() as c:
        c.execute("UPDATE projects SET primary_domain=? WHERE id=?", (HOST, pid))
    page_id = add_page(svc, pid)
    recent = add_image(svc, pid, f"{BASE}/dun.png", page_id=page_id, last_fetched_at=_ago(days=1),
                       last_status=200, sha256="h-dun", etag='"v1"')
    stale = add_image(svc, pid, f"{BASE}/eski.png", page_id=page_id, last_fetched_at=_ago(days=8),
                      last_status=200, sha256="h-eski", width=32, height=16, format="png", etag='"v1"')
    add_image(svc, pid, f"{BASE}/yetim-eski.png", last_fetched_at=_ago(days=30), last_status=200, sha256="h-y")
    failed_old = add_image(svc, pid, f"{BASE}/hata-dun.png", page_id=page_id, last_fetched_at=_ago(hours=30),
                           last_status=500)
    add_image(svc, pid, f"{BASE}/hata-simdi.png", page_id=page_id, last_fetched_at=_ago(hours=1), last_status=500)
    with svc.db.tx() as c:   # gece taraması: tüm görseller yeniden görüldü (last_seen_at = şimdi)
        c.execute("UPDATE images SET last_seen_at=?, first_seen_at=? WHERE project_id=?",
                  (now_iso(), _ago(days=60), pid))

    site = EtagSite()
    client = httpx2.Client(transport=httpx2.MockTransport(site.handler))
    result = svc.images.fetch_due(pid, client=client, trusted_hosts=frozenset({HOST}))

    assert sorted(p for p, _ in site.requests) == ["/eski.png", "/hata-dun.png"]
    assert dict(site.requests)["/eski.png"] == '"v1"', "ölçüsü olan görsel koşullu istenir"
    assert dict(site.requests)["/hata-dun.png"] is None, "başarısız indirmede koşullu istek yok"
    assert result["unchanged"] == 1 and result["fetched"] == 1 and result["checked"] == 2
    row = svc.db.one("SELECT * FROM images WHERE id=?", (stale,))
    assert row["sha256"] == "h-eski" and row["last_status"] == 200 and row["width"] == 32
    assert row["last_fetched_at"] > _ago(minutes=1)
    fixed = svc.db.one("SELECT * FROM images WHERE id=?", (failed_old,))
    assert fixed["last_status"] == 200 and fixed["etag"] == '"v1"'
    assert fixed["last_modified"] == "Mon, 02 Nov 2026 10:00:00 GMT"
    assert svc.db.scalar("SELECT last_fetched_at FROM images WHERE id=?", (recent,)) < _ago(hours=20)
    # İkinci çalıştırmada vadesi gelen kalmadı: hiç istek atılmaz.
    assert not svc.images.has_due(pid)
    site.requests.clear()
    assert svc.images.fetch_due(pid, client=client, trusted_hosts=frozenset({HOST}))["checked"] == 0
    assert site.requests == []


def test_preview_bytes_round_trip(svc: Services) -> None:
    pid = make_project(svc)
    with svc.db.tx() as c:
        c.execute("UPDATE projects SET primary_domain=? WHERE id=?", (HOST, pid))
    image_id = add_image(svc, pid, f"{BASE}/var-olan.png")

    site = ImageSite()
    client = httpx2.Client(transport=httpx2.MockTransport(site.handler))
    svc.images.fetch_due(pid, client=client, trusted_hosts=frozenset({HOST}))

    data = svc.images.preview_bytes(pid, image_id)
    assert data == minimal_png(32, 16)


# --- API uçları -------------------------------------------------------------------------------------------


def test_api_summary_and_list(client: Any, svc: Services) -> None:
    pid = make_project(svc)
    add_image(svc, pid, "https://ornek.com/yetim.png")

    r = client.get(f"/api/projects/{pid}/images/summary")
    assert r.status_code == 200 and r.json()["total"] == 1

    r = client.get(f"/api/projects/{pid}/images", params={"filter": "orphan"})
    assert r.status_code == 200 and len(r.json()["items"]) == 1

    r = client.get(f"/api/projects/{pid}/images", params={"filter": "bilinmeyen-filtre"})
    assert r.status_code == 400


def test_api_manual_fetch_queues_one_job_with_audit(client: Any, svc: Services) -> None:
    pid = make_project(svc)
    add_image(svc, pid, "https://ornek.com/a.png")
    hdr = {"X-PCC-Request": "1"}

    r = client.post(f"/api/projects/{pid}/images/fetch", headers=hdr)
    assert r.status_code == 202, r.text
    assert r.json()["created"] is True
    job = svc.db.one("SELECT kind, payload_json FROM jobs WHERE id=?", (r.json()["job_id"],))
    assert job is not None and job["kind"] == "images.fetch"

    again = client.post(f"/api/projects/{pid}/images/fetch", headers=hdr)
    assert again.status_code == 202 and again.json()["created"] is False, "aynı proje için ikinci iş açılmaz"
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='images.fetch'") >= 1

    assert client.post("/api/projects/99999/images/fetch", headers=hdr).status_code == 404


def test_foreign_host_block_is_not_missing(svc: Services) -> None:
    """Başka sitenin 403'ü (ör. Wikimedia) eksik değil "doğrulanamadı"dır; kendi sitenin 403'ü eksiktir."""
    pid = make_project(svc)
    with svc.db.tx() as c:
        c.execute("UPDATE projects SET primary_domain=? WHERE id=?", (HOST, pid))
    page_id = add_page(svc, pid)
    now = now_iso()
    add_image(svc, pid, "https://upload.wikimedia.org/a.jpg", page_id=page_id, last_fetched_at=now, last_status=403)
    add_image(svc, pid, "https://upload.wikimedia.org/b.jpg", page_id=page_id, last_fetched_at=now, last_status=404)
    add_image(svc, pid, f"{BASE}/kendi.jpg", page_id=page_id, last_fetched_at=now, last_status=403)
    add_image(svc, pid, "https://api.gorsel.test/proxy.png", page_id=page_id, last_fetched_at=now, last_status=429)
    by_kind = {f["kind"]: f["count"] for f in svc.images.summary(pid)["filters"]}
    assert by_kind["missing"] == 3 and by_kind["blocked"] == 1
    blocked = svc.images.list(pid, filter_kind="blocked")["items"]
    assert [i["url"] for i in blocked] == ["https://upload.wikimedia.org/a.jpg"]
    missing = {i["url"] for i in svc.images.list(pid, filter_kind="missing")["items"]}
    assert missing == {"https://upload.wikimedia.org/b.jpg", f"{BASE}/kendi.jpg", "https://api.gorsel.test/proxy.png"}


def test_filter_lists_show_usage_pages(svc: Services) -> None:
    pid = make_project(svc)
    page_id = add_page(svc, pid, "https://ornek.com/yazi")
    add_image(svc, pid, "https://ornek.com/buyuk.webp", page_id=page_id, format="webp", bytes=900_000,
              last_fetched_at=now_iso(), last_status=200)
    items = svc.images.list(pid, filter_kind="large")["items"]
    assert items[0]["pages"] == ["https://ornek.com/yazi"]


def test_fetch_due_rechecks_problem_images_daily(svc: Services) -> None:
    """Büyük görsel sitede küçültülünce 7 gün beklemeden (24 saat sonra) yeniden indirilir ve sıranın başına geçer."""
    pid = make_project(svc)
    with svc.db.tx() as c:
        c.execute("UPDATE projects SET primary_domain=? WHERE id=?", (HOST, pid))
    page_id = add_page(svc, pid)
    two_days = "2026-01-01T00:00:00.000Z"
    add_image(svc, pid, f"{BASE}/hic-indirilmemis.png", page_id=page_id)
    add_image(svc, pid, f"{BASE}/var-olan.png", page_id=page_id, format="webp", bytes=900_000,
              last_fetched_at=two_days, last_status=200)
    site = ImageSite()
    client = httpx2.Client(transport=httpx2.MockTransport(site.handler))
    svc.images.fetch_due(pid, client=client, trusted_hosts=frozenset({HOST}), limit=1)
    assert site.requests == ["/var-olan.png"]
    row = svc.db.one("SELECT bytes FROM images WHERE url=?", (f"{BASE}/var-olan.png",))
    assert row["bytes"] < 900_000
