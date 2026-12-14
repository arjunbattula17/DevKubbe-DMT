# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""SEO Çalışmaları (Faz 56): çalışma notu, proje çizelgesi, geçmiş, arşiv, üyelik süzgeci, etki takvimi."""

from __future__ import annotations

import re
import shutil
from collections import Counter
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pcc.db.database import Database
from pcc.db.migrate import MIGRATIONS_DIR, migrate
from pcc.seowork import service as seowork_service
from pcc.seowork.service import SeoWorkError
from pcc.server_guard import permitted
from pcc.services import Services
from pcc.team import access


def _project(svc: Services, name: str, domain: str) -> int:
    return svc.projects.create({"name": name, "primary_domain": domain})["id"]


@pytest.fixture(autouse=True)
def _fixed_today(monkeypatch: pytest.MonkeyPatch) -> None:
    from datetime import date
    monkeypatch.setattr(seowork_service, "tr_today", lambda: date(2026, 11, 4))


def test_bos_kurulum_calisma_tasimaz(svc: Services) -> None:
    # Faz 90: yeni kurulum baseline.sql ile açılır; 0046'nın kişisel "Backlink çalışması" tohum kaydı ona girmez.
    board = svc.seowork.board()
    assert board["works"] == [] and board["cells"] == []


def _old_migration(name: str) -> str:
    """Eski migration'ın tohum kayıtları (slug'lar dosyadan okunur; açık depoda eski dosyalar yoktur)."""
    path = MIGRATIONS_DIR / name
    if not path.exists():
        pytest.skip("eski migration dosyaları bu ağaçta yok (açık depo)")
    return path.read_text(encoding="utf-8")


def test_baslangic_kaydi_slug_eslesirse_hucre_yazar(tmp_path: Path) -> None:
    seeded = re.findall(r"SELECT '([a-z0-9-]+)'(?: AS slug)?, '(\d{4}-\d{2}-\d{2})'",
                        _old_migration("0046_seo_calismalari.sql"))
    assert len(seeded) == 3
    before = tmp_path / "m1"
    before.mkdir()
    for f in MIGRATIONS_DIR.glob("*.sql"):
        if f.name < "0046":
            shutil.copy(f, before / f.name)
    db = Database(tmp_path / "x.db")
    db.init()
    migrate(db, tmp_path / "yedek", before)
    with db.tx() as c:
        for i, slug in enumerate([*(s for s, _ in seeded), "eslesmeyen-proje"], start=1):
            c.execute("INSERT INTO projects(id, slug, name, created_at, updated_at) VALUES (?, ?, ?, 'x', 'x')",
                      (i, slug, slug))
    shutil.copy(MIGRATIONS_DIR / "0046_seo_calismalari.sql", before)
    migrate(db, tmp_path / "yedek", before)
    rows = db.query("SELECT p.slug, c.status, c.work_date FROM seo_work_projects c JOIN projects p"
                    " ON p.id=c.project_id ORDER BY p.slug")
    assert [(r["slug"], r["status"], r["work_date"]) for r in rows] == sorted((s, "yapildi", d) for s, d in seeded)
    assert db.scalar("SELECT count(*) FROM seo_work_history") == 3
    db.close_all()


def test_cizelge_sayimlari_ve_gecmis(svc: Services) -> None:
    a = _project(svc, "Alfa", "alfa.test")
    b = _project(svc, "Beta", "beta.test")
    _project(svc, "Gama", "gama.test")
    work = svc.seowork.create({"title": "Yapısal veri: FAQ", "category": "yapisal_veri",
                               "description": "Sık sorulanlara FAQPage şeması — Arapça: الأسئلة الشائعة"})
    svc.seowork.set_cell(work["id"], a, {"status": "yapildi"})
    svc.seowork.set_cell(work["id"], b, {"status": "gerekmez", "work_date": "2026-11-01", "note": "SSS yok"})
    board = svc.seowork.board()
    w = next(x for x in board["works"] if x["id"] == work["id"])
    assert w["counts"]["yapildi"] == 1 and w["counts"]["gerekmez"] == 1 and w["counts"]["yapilmadi"] == 1
    assert w["counts"]["applicable"] == 2 and w["category_tr"] == "Yapısal veri"
    cell_a = next(c for c in board["cells"] if c["project_id"] == a and c["work_id"] == work["id"])
    assert cell_a["work_date"] == "2026-11-04" and cell_a["status_tr"] == "Yapıldı"  # tarih verilmezse bugün
    cell_b = next(c for c in board["cells"] if c["project_id"] == b and c["work_id"] == work["id"])
    assert cell_b["work_date"] is None  # "gerekmez"de tarih tutulmaz
    # Değişmeyen kayıt geçmiş üretmez; durum geri alınabilir ve geçmişe yazılır.
    svc.seowork.set_cell(work["id"], a, {"status": "yapildi", "work_date": "2026-11-04"})
    svc.seowork.set_cell(work["id"], a, {"status": "yapilmadi"})
    detail = svc.seowork.detail(work["id"])
    assert [(h["from_status"], h["to_status"]) for h in detail["history"] if h["project_id"] == a] == [
        ("yapildi", "yapilmadi"), ("yapilmadi", "yapildi")]
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='seowork.cell'") == 3


def test_dogrulama_hatalari_turkce(svc: Services) -> None:
    a = _project(svc, "Alfa", "alfa.test")
    work = svc.seowork.create({"title": "Hız: görsel sıkıştırma", "category": "hiz"})
    with pytest.raises(SeoWorkError, match="ileri bir gün"):
        svc.seowork.set_cell(work["id"], a, {"status": "yapildi", "work_date": "2026-12-01"})
    with pytest.raises(SeoWorkError, match="Geçersiz tarih"):
        svc.seowork.set_cell(work["id"], a, {"status": "planlandi", "work_date": "2026-02-30"})
    with pytest.raises(SeoWorkError, match="zaten var"):
        svc.seowork.create({"title": "hız: GÖRSEL sıkıştırma"})
    with pytest.raises(SeoWorkError, match="Geçersiz çalışma türü"):
        svc.seowork.create({"title": "X", "category": "yok"})
    # Planlanan ileri tarih kabul edilir.
    cell = svc.seowork.set_cell(work["id"], a, {"status": "planlandi", "work_date": "2026-12-01"})
    assert cell["work_date"] == "2026-12-01"


def test_arsiv_silmez_ve_kilitler(svc: Services) -> None:
    a = _project(svc, "Alfa", "alfa.test")
    work = svc.seowork.create({"title": "Yerel SEO: işletme profili", "category": "yerel"})
    svc.seowork.set_cell(work["id"], a, {"status": "suruyor"})
    svc.seowork.set_archived(work["id"], True)
    assert all(w["id"] != work["id"] for w in svc.seowork.board()["works"])
    assert any(w["id"] == work["id"] for w in svc.seowork.board(include_archived=True)["works"])
    with pytest.raises(SeoWorkError, match="Arşivdeki"):
        svc.seowork.set_cell(work["id"], a, {"status": "yapildi"})
    assert svc.db.scalar("SELECT count(*) FROM seo_work_projects WHERE work_id=?", (work["id"],)) == 1
    # Aynı adla yeni çalışma açılabilir; eskisi arşivden çıkarılmak istenirse ad çakışması söylenir.
    svc.seowork.create({"title": "Yerel SEO: işletme profili"})
    with pytest.raises(SeoWorkError, match="zaten var"):
        svc.seowork.set_archived(work["id"], False)


def test_uyelik_suzgeci(svc: Services, monkeypatch: pytest.MonkeyPatch) -> None:
    a = _project(svc, "Alfa", "alfa.test")
    b = _project(svc, "Beta", "beta.test")
    work = svc.seowork.create({"title": "İçerik: güncelleme", "category": "icerik"})
    svc.seowork.set_cell(work["id"], b, {"status": "yapildi", "note": "gizli proje"})
    only_a = frozenset({a})
    monkeypatch.setattr(seowork_service, "visible_projects", lambda db: only_a)
    monkeypatch.setattr(access, "visible_projects", lambda db: only_a)
    board = svc.seowork.board()
    assert [p["id"] for p in board["projects"]] == [a]
    assert all(c["project_id"] == a for c in board["cells"])
    assert all(h["project_id"] in (a, None) for h in svc.seowork.detail(work["id"])["history"])
    with pytest.raises(SeoWorkError, match="üyesi değilsiniz"):
        svc.seowork.set_cell(work["id"], b, {"status": "yapilmadi"})


def test_proje_ozeti_ve_etki_takvimi(svc: Services) -> None:
    a = _project(svc, "Alfa", "alfa.test")
    work = svc.seowork.create({"title": "Teknik: hreflang", "category": "teknik"})
    svc.seowork.create({"title": "Backlink çalışması", "category": "backlink"})
    svc.seowork.set_cell(work["id"], a, {"status": "yapildi", "work_date": "2026-10-20", "note": "tr/ar"})
    rows = {r["title"]: r for r in svc.seowork.for_project(a)}
    assert rows["Teknik: hreflang"]["status"] == "yapildi"
    assert rows["Backlink çalışması"]["status"] == "yapilmadi"  # satırı olmayan çalışma
    notes = [n for n in svc.impact.calendar_notes(a) if n["source"] == "seo_work"]
    assert notes == [{"id": None, "project_id": a, "kind": "seo_work", "date_start": "2026-10-20", "date_end": None,
                      "title_tr": "Teknik: hreflang", "note_tr": "tr/ar", "source": "seo_work", "created_at": None,
                      "kind_tr": "SEO çalışması", "source_tr": "SEO Çalışmaları"}]
    from pcc.impact.service import ImpactError
    with pytest.raises(ImpactError):
        svc.impact.add_calendar_note(a, kind="seo_work", date_start="2026-10-20", date_end=None, title_tr="x")


def test_api(client: TestClient, svc: Services) -> None:
    a = _project(svc, "Alfa", "alfa.test")
    r = client.post("/api/seo-works", json={"title": "GEO: llms.txt", "category": "geo", "reference": "https://x.test"})
    assert r.status_code == 200, r.text
    wid = r.json()["id"]
    assert client.post("/api/seo-works", json={"title": "Y", "category": "bilinmez"}).status_code == 422
    r = client.post(f"/api/seo-works/{wid}/projects/{a}", json={"status": "yapildi", "work_date": "2026-11-03",
                                                                 "evidence": "https://alfa.test/llms.txt"})
    assert r.status_code == 200 and r.json()["evidence"] == "https://alfa.test/llms.txt"
    r = client.post(f"/api/seo-works/{wid}/projects/{a}", json={"status": "yapildi", "work_date": "03.11.2026"})
    assert r.status_code == 400 and "Geçersiz tarih" in r.json()["detail"]
    assert client.post(f"/api/seo-works/9999/projects/{a}", json={"status": "yapildi"}).status_code == 404
    r = client.post(f"/api/seo-works/{wid}", json={"description": "Kök dizine llms.txt"})
    assert r.status_code == 200 and r.json()["description"] == "Kök dizine llms.txt"
    assert r.json()["title"] == "GEO: llms.txt"
    board = client.get("/api/seo-works").json()
    assert any(c["work_id"] == wid and c["project_id"] == a for c in board["cells"])
    assert client.get(f"/api/seo-works/{wid}").json()["work"]["counts"]["yapildi"] == 1
    assert client.get(f"/api/projects/{a}/seo-works").status_code == 200
    assert client.post(f"/api/seo-works/{wid}/archive", json={"archived": True}).json()["archived_at"]


def test_sunucu_yetkileri() -> None:
    for path in ("/api/seo-works", "/api/seo-works/3", "/api/seo-works/3/projects/1"):
        assert permitted("editor", "POST", path), path
        assert not permitted("viewer", "POST", path), path
    assert not permitted("editor", "POST", "/api/seo-works/3/archive")
    assert permitted("viewer", "GET", "/api/seo-works")


# --- Faz 56b: yayın yerleri -------------------------------------------------------------------------------------
_CSV = (
    "\ufeffID,Platform,Category,Priority Score,Platform URL,Account Status,Publication Title,Publication Type,"
    "Target Keyword Cluster,Search Intent,Target Website URL,Anchor Text,Published URL,Link Rel,HTTP Status,"
    "Indexability,Index Status,Publication Date,Last Verification Date,SEO Relevance,GEO Relevance,"
    "Content Quality Assessment,Operation Status,Issues,Next Action\n"
    "wordpress,WordPress.com,A,9,https://wordpress.com/,-,Kurban Rehberi &amp; Sorular,yazi,kurban,bilgi,"
    "https://alfa.test/blog/kurban,kurban rehberi,https://alfa.wordpress.com/2026/10/28/rehber/,takipli ×2,200,"
    "İndekslenebilir,Kontrol edilmedi,2026-10-28,2026-10-29,Yüksek,-,-,VERIFIED,\"2 bağlantı, 2 takipli\",-\n"
    "blogger,Blogger,A,9,https://www.blogger.com/,-,هل مطار صبيحة مناسب,yazi,x,bilgi,https://alfa.test/ar,"
    "دليل,https://alfa.blogspot.com/2026/11/ar.html,noopener nofollow ×1,200,-,-,2026-11-01,-,Yüksek,-,-,"
    "PUBLISHED,-,-\n"
    "medium,Medium,A,8,https://medium.com/,-,Başlık,yazi,x,bilgi,https://alfa.test,alfa,-,-,-,-,-,-,-,-,-,-,"
    "SKIPPED,-,-\n"
    "linktree,Linktree,B,7,https://linktr.ee/,-,Alfa,link,marka,marka,https://alfa.test,alfa.test,"
    "https://linktr.ee/alfa,-,200,-,-,2026-10-30,-,-,-,-,INELIGIBLE,noindex; hedef bağlantı yok,-\n"
)


def test_bot_csv_okuma() -> None:
    from pcc.seowork.links import LinkInputError, parse_bot_csv
    parsed = parse_bot_csv(_CSV)
    assert parsed["skipped"] == 1 and parsed["problems"] == []
    by_url = {x["url"]: x for x in parsed["links"]}
    wp = by_url["https://alfa.wordpress.com/2026/10/28/rehber/"]
    assert (wp["status"], wp["rel"], wp["kind"], wp["published_on"], wp["verified_on"]) == (
        "dogrulandi", "takipli", "yazi", "2026-10-28", "2026-10-29")
    assert wp["title"] == "Kurban Rehberi &amp; Sorular"  # HTML varlığı olduğu gibi saklanır (gösterimde metin)
    ar = by_url["https://alfa.blogspot.com/2026/11/ar.html"]
    assert (ar["status"], ar["rel"], ar["verified_on"], ar["title"]) == ("yayinda", "takipsiz", None,
                                                                        "هل مطار صبيحة مناسب")
    lt = by_url["https://linktr.ee/alfa"]
    assert (lt["status"], lt["kind"], lt["rel"], lt["note"]) == ("sorunlu", "baglanti_sayfasi", "bilinmiyor",
                                                                 "noindex; hedef bağlantı yok")
    with pytest.raises(LinkInputError, match="tanınmadı"):
        parse_bot_csv("a,b\n1,2\n")


def test_yayin_yerleri_baslangic_kaydi(tmp_path: Path) -> None:
    sql = _old_migration("0047_seo_yayin_yerleri.sql")
    want = Counter(re.findall(r"INSERT INTO _seed_links VALUES \('([a-z0-9-]+)'", sql))
    started = re.search(r"JOIN projects p ON p\.slug = '([a-z0-9-]+)'", sql)
    assert len(want) == 4 and started is not None
    before = tmp_path / "m1"
    before.mkdir()
    for f in MIGRATIONS_DIR.glob("*.sql"):
        if f.name < "0047":
            shutil.copy(f, before / f.name)
    db = Database(tmp_path / "x.db")
    db.init()
    migrate(db, tmp_path / "yedek", before)
    with db.tx() as c:
        for i, slug in enumerate([*want, "eslesmeyen-proje"], start=1):
            c.execute("INSERT INTO projects(id, slug, name, created_at, updated_at) VALUES (?, ?, ?, 'x', 'x')",
                      (i, slug, slug))
    shutil.copy(MIGRATIONS_DIR / "0047_seo_yayin_yerleri.sql", before)
    migrate(db, tmp_path / "yedek", before)
    counts = {r["slug"]: r["n"] for r in db.query(
        "SELECT p.slug, count(*) AS n FROM seo_work_links l JOIN projects p ON p.id=l.project_id GROUP BY p.slug")}
    assert counts == dict(want)
    assert db.scalar("SELECT count(*) FROM seo_work_links WHERE source='web_arama' AND kind='tanitim'") == 2
    cell = db.one("SELECT c.status, c.work_date FROM seo_work_projects c JOIN projects p ON p.id=c.project_id"
                  " WHERE p.slug=?", (started.group(1),))
    assert (cell["status"], cell["work_date"]) == ("suruyor", "2026-11-04")
    assert db.scalar("SELECT count(*) FROM seo_work_history WHERE note LIKE 'Yayın yerleri içe aktarıldı%'") == 4
    db.close_all()


def test_yayin_yeri_ekle_guncelle(svc: Services) -> None:
    a = _project(svc, "Alfa", "alfa.test")
    work = svc.seowork.create({"title": "Backlink: tanıtım yazıları", "category": "backlink"})
    link = svc.seowork.add_link(work["id"], a, {"url": "https://www.haber.test/alfa-ile-umre", "platform": "Haber",
                                                "kind": "tanitim", "published_on": "2026-02-26"})
    assert (link["host"], link["source"], link["status_tr"], link["kind_tr"]) == (
        "haber.test", "elle", "Yayında", "Tanıtım yazısı")
    with pytest.raises(SeoWorkError, match="zaten kayıtlı"):
        svc.seowork.add_link(work["id"], a, {"url": "https://www.haber.test/alfa-ile-umre"})
    with pytest.raises(SeoWorkError, match="http"):
        svc.seowork.add_link(work["id"], a, {"url": "javascript:alert(1)"})
    with pytest.raises(SeoWorkError, match="ileri bir gün"):
        svc.seowork.add_link(work["id"], a, {"url": "https://b.test/x", "published_on": "2026-12-01"})
    svc.seowork.add_link(work["id"], a, {"url": "https://forum.test/konu/1", "kind": "forum", "rel": "takipli"})
    board = svc.seowork.board()
    w = next(x for x in board["works"] if x["id"] == work["id"])
    assert w["links"] == {"active": 2, "hosts": 2}
    updated = svc.seowork.update_link(work["id"], link["id"], {**link, "status": "kaldirildi", "note": "kalktı"})
    assert updated["status"] == "kaldirildi"
    lc = next(x for x in svc.seowork.board()["link_counts"] if x["work_id"] == work["id"])
    assert (lc["active"], lc["followed"]) == (1, 1)
    assert svc.db.scalar("SELECT count(*) FROM seo_work_links WHERE work_id=?", (work["id"],)) == 2  # silinmez
    notes = [h["note"] for h in svc.seowork.detail(work["id"])["history"]]
    assert "Yayın yeri güncellendi: haber.test (Yayında → Kaldırıldı)" in notes
    assert {r["title"]: r for r in svc.seowork.for_project(a)}["Backlink: tanıtım yazıları"]["link_count"] == 1
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='seowork.link'") == 3


def test_takip_csv_ice_aktarma(svc: Services) -> None:
    a = _project(svc, "Alfa", "alfa.test")
    work = svc.seowork.create({"title": "Backlink: bot", "category": "backlink"})
    preview = svc.seowork.import_links(work["id"], a, _CSV, confirm=False)
    assert (preview["new"], preview["updated"], preview["skipped"], preview["applied"]) == (3, 0, 1, False)
    assert svc.db.scalar("SELECT count(*) FROM seo_work_links") == 0  # önizleme yazmaz
    done = svc.seowork.import_links(work["id"], a, _CSV, confirm=True)
    assert done["applied"] and done["new"] == 3
    rows = {r["url"]: r for r in svc.seowork.detail(work["id"])["links"]}
    assert all(r["source"] == "backlink_bot" for r in rows.values())
    again = svc.seowork.import_links(work["id"], a, _CSV, confirm=True)
    assert (again["new"], again["updated"], again["unchanged"], again["applied"]) == (0, 0, 3, False)
    # Elle kaldırıldı denen kayıt ve elle yazılan not eski dosyayla geri dönmez.
    lt = rows["https://linktr.ee/alfa"]
    svc.seowork.update_link(work["id"], lt["id"], {**lt, "status": "kaldirildi"})
    wp = rows["https://alfa.wordpress.com/2026/10/28/rehber/"]
    with svc.db.tx() as c:
        c.execute("UPDATE seo_work_links SET source='elle', note='elle not' WHERE id=?", (wp["id"],))
    svc.seowork.import_links(work["id"], a, _CSV.replace("2026-10-29", "2026-11-03"), confirm=True)
    rows = {r["url"]: r for r in svc.seowork.detail(work["id"])["links"]}
    assert rows["https://linktr.ee/alfa"]["status"] == "kaldirildi"
    assert (rows[wp["url"]]["note"], rows[wp["url"]]["verified_on"]) == ("elle not", "2026-11-03")
    with pytest.raises(SeoWorkError, match="tanınmadı"):
        svc.seowork.import_links(work["id"], a, "x,y\n", confirm=True)
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='seowork.import'") == 2


def test_yayin_yerleri_api_ve_yetki(client: TestClient, svc: Services) -> None:
    a = _project(svc, "Alfa", "alfa.test")
    wid = client.post("/api/seo-works", json={"title": "Backlink: API", "category": "backlink"}).json()["id"]
    r = client.post(f"/api/seo-works/{wid}/projects/{a}/links", json={"url": "https://x.test/a", "kind": "forum"})
    assert r.status_code == 200, r.text
    lid = r.json()["id"]
    assert client.post(f"/api/seo-works/{wid}/projects/{a}/links", json={"url": "x", "kind": "yok"}).status_code == 422
    r = client.post(f"/api/seo-works/{wid}/links/{lid}", json={"url": "https://x.test/a", "status": "dogrulandi"})
    assert r.status_code == 200 and r.json()["status"] == "dogrulandi"
    assert client.post(f"/api/seo-works/{wid}/links/9999", json={"url": "https://x.test/a"}).status_code == 404
    r = client.post(f"/api/seo-works/{wid}/projects/{a}/links/import", json={"text": _CSV})
    assert r.status_code == 200 and r.json()["new"] == 3 and not r.json()["applied"]
    assert len(client.get(f"/api/seo-works/{wid}").json()["links"]) == 1
    for path in (f"/api/seo-works/{wid}/projects/{a}/links", f"/api/seo-works/{wid}/projects/{a}/links/import",
                 f"/api/seo-works/{wid}/links/{lid}"):
        assert permitted("editor", "POST", path), path
        assert not permitted("viewer", "POST", path), path
