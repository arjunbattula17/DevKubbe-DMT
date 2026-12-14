# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Blog Merkezi servisi ve API: kaynak taraması, canlı veriyle birleştirme (ölçülmemiş = None), akıllı canlı
kontrol işi, onaylı yayına alma (önizleme dosyaya dokunmaz), doğrulama ve denetim kaydı."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pcc.services import Services
from pcc.timeutil import now_iso
from test_blog_sources import _kurban_repo


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, stdin=subprocess.DEVNULL)


@pytest.fixture
def site(svc: Services, tmp_path: Path) -> tuple[int, Path]:
    repo = _kurban_repo(tmp_path / "ornekbagis")
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "ilk")
    pid = svc.projects.create({"name": "Kurban", "primary_domain": "ornekbagis.com"})["id"]
    svc.projects.update(pid, {"local_repo_path": str(repo)})
    return pid, repo


def _page(svc: Services, pid: int, path: str, status: int, fields: dict | None = None) -> int:
    now = now_iso()
    with svc.db.tx() as c:
        cur = c.execute("INSERT INTO pages(project_id, url, path, page_type, state, last_status, first_seen_at,"
                        " last_seen_at, last_checked_at) VALUES (?,?,?,?,?,?,?,?,?)",
                        (pid, f"https://ornekbagis.com{path}", path, "blog_article",
                         "ok" if status < 400 else "error", status, now, now, now))
        page_id = int(cur.lastrowid or 0)
        if fields is not None:
            snap = c.execute("INSERT INTO page_snapshots(page_id, fetched_at, status, fields_json, hashes_json,"
                             " extractor_version) VALUES (?,?,?,?,?,?)",
                             (page_id, now, status, json.dumps(fields), "{}", "1")).lastrowid
            c.execute("UPDATE pages SET current_snapshot_id=? WHERE id=?", (snap, page_id))
    return page_id


def test_tarama_ve_listeleme(client: TestClient, svc: Services, site: tuple[int, Path]) -> None:
    pid, _ = site
    r = client.post(f"/api/blog/{pid}/refresh")
    assert r.status_code == 200, r.text
    assert r.json()["scan"] == {"adapter": "ts_post_files", "posts": 2, "error": None, "removed": 0}
    body = client.get(f"/api/blog/{pid}/posts").json()
    assert body["source"]["can_publish"] is True
    states = {p["slug"]: p["state"] for p in body["posts"]}
    assert states == {"adina-bagis": "draft", "aile": "draft"}
    post = next(p for p in body["posts"] if p["slug"] == "adina-bagis")
    assert post["live"] is None                      # hiç taranmadı: canlı değer uydurulmaz
    assert post["source"]["image_count"] == 2 and post["url"] == "https://ornekbagis.com/blog/adina-bagis"
    ov = {o["project_id"]: o for o in client.get("/api/blog/overview").json()}
    assert ov[pid]["counts"]["all"] == 2 and ov[pid]["counts"]["draft"] == 2 and ov[pid]["counts"]["published"] == 0
    assert ov[pid]["drafts_visible"] is True


def test_yayina_alma_onizleme_onay_ve_kayit(client: TestClient, svc: Services, site: tuple[int, Path]) -> None:
    pid, repo = site
    client.post(f"/api/blog/{pid}/refresh")
    target = repo / "src" / "data" / "blog" / "posts" / "aile.ts"
    before = target.read_bytes()
    pre = client.post(f"/api/blog/{pid}/publish", json={"slugs": ["aile"]}).json()
    assert pre["applied"] is False and pre["publishable"] == ["aile"]
    assert pre["files"] == [{"path": "src/data/blog/posts/aile.ts", "dirty": False}]
    assert target.read_bytes() == before            # önizleme dosyaya dokunmaz
    done = client.post(f"/api/blog/{pid}/publish", json={"slugs": ["aile"], "confirm": True}).json()
    assert done["applied"] is True
    assert b"draft: true" not in target.read_bytes()
    body = client.get(f"/api/blog/{pid}/posts").json()
    aile = next(p for p in body["posts"] if p["slug"] == "aile")
    assert aile["status"] == "published" and aile["published_by_pcc_at"]
    assert aile["state"] == "push_pending"           # dosya değişti, push edilmedi
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='blog.publish'") == 1
    detail = client.get(f"/api/blog/{pid}/posts/aile").json()
    assert detail["publish_log"] and detail["analysis"]["word_count"]


def test_canli_veri_ve_akilli_kontrol(client: TestClient, svc: Services, site: tuple[int, Path]) -> None:
    pid, repo = site
    client.post(f"/api/blog/{pid}/publish", json={"slugs": ["adina-bagis", "aile"], "confirm": True})
    _git(repo, "commit", "-am", "yayin")
    page_id = _page(svc, pid, "/blog/adina-bagis", 200,
                    {"word_count": 950, "images_count": {"total": 4, "missing_alt": 1},
                     "links_count": {"internal": 12, "external": 2}, "title": "Bağış"})
    gone = _page(svc, pid, "/blog/eski", 404)
    with svc.db.tx() as c:
        c.execute("INSERT INTO links(project_id, source_page_id, target_url, target_page_id, internal, in_content)"
                  " VALUES (?,?,?,?,1,1)", (pid, page_id, "https://ornekbagis.com/blog/eski", gone))
    r = client.post(f"/api/blog/{pid}/refresh").json()
    # adina-bagis az önce kontrol edildi ama PCC'den yayına alındıktan sonra mı? Kayıt sonra → yeniden kontrol.
    job = svc.db.one("SELECT kind, payload_json, dedupe_key FROM jobs WHERE id=?", (r["job_id"],))
    assert job["kind"] == "crawl.pages" and job["dedupe_key"] == f"blog.live:{pid}"
    assert "https://ornekbagis.com/blog/aile" in json.loads(job["payload_json"])["urls"]
    body = client.get(f"/api/blog/{pid}/posts").json()
    bag = next(p for p in body["posts"] if p["slug"] == "adina-bagis")
    assert bag["state"] == "live"
    assert bag["live"]["word_count"] == 950 and bag["live"]["broken_links"] == 1
    assert bag["live"]["images_missing_alt"] == 1
    again = client.post(f"/api/blog/{pid}/refresh").json()
    assert again["job_id"] == r["job_id"]           # bekleyen iş varken yenisi açılmaz


def test_noindex_taslak_sorun_sayilmaz(client: TestClient, svc: Services, site: tuple[int, Path]) -> None:
    """Faz 67: site taslağı noindex önizleme olarak açıyorsa (ornekseyahat) "canlıda taslak" sorunu değildir; noindex
    olmadan açılan taslak ve noindex yayındaki yazı sorundur."""
    pid, _ = site
    _page(svc, pid, "/blog/aile", 200, {"robots": "noindex, nofollow", "title": "Aile"})
    _page(svc, pid, "/blog/adina-bagis", 200, {"robots": "index, follow", "title": "Bağış"})
    client.post(f"/api/blog/{pid}/refresh")
    posts = {p["slug"]: p for p in client.get(f"/api/blog/{pid}/posts").json()["posts"]}
    assert posts["aile"]["state"] == "draft" and "problem" not in posts["aile"]["flags"]
    assert posts["adina-bagis"]["state"] == "live_but_draft" and "problem" in posts["adina-bagis"]["flags"]


def test_tumunu_kontrol_onay_ister(client: TestClient, site: tuple[int, Path]) -> None:
    pid, _ = site
    assert client.post(f"/api/blog/{pid}/recheck-all", json={}).status_code == 400


def test_kaynak_secimi_ve_hatali_bicim(client: TestClient, site: tuple[int, Path]) -> None:
    pid, _ = site
    r = client.put(f"/api/blog/{pid}/source", json={"adapter": "ts_metadata"})
    assert r.status_code == 400 and "bulunamadı" in r.json()["detail"]
    r = client.put(f"/api/blog/{pid}/source", json={"adapter": "crawl_only"})
    assert r.json()["adapter"] == "crawl_only" and r.json()["mode"] == "manual"
    assert client.post(f"/api/blog/{pid}/publish", json={"slugs": ["aile"]}).status_code == 400
    assert client.put(f"/api/blog/{pid}/source", json={"adapter": "auto"}).json()["adapter"] == "ts_post_files"


def test_dogrulama_basarisizsa_geri_alinir(svc: Services, site: tuple[int, Path],
                                           monkeypatch: pytest.MonkeyPatch) -> None:
    from pcc.blog import sources
    from pcc.projects import ProjectError

    pid, repo = site
    svc.blog.scan(pid)
    target = repo / "src" / "data" / "blog" / "posts" / "aile.ts"
    before = target.read_bytes()
    monkeypatch.setattr(sources.TsPostFiles, "scan", lambda self: [])
    monkeypatch.setattr(sources.TsPostFiles, "plan_publish",
                        lambda self, slugs, today: ([sources.FileEdit(target, before, before + b"//")], {}))
    with pytest.raises(ProjectError, match="geri alındı"):
        svc.blog.publish(pid, ["aile"], confirm=True)
    assert target.read_bytes() == before


def _redirect_page(svc: Services, pid: int, path: str) -> None:
    now = now_iso()
    with svc.db.tx() as c:
        c.execute("INSERT INTO pages(project_id, url, path, page_type, state, last_status, first_seen_at,"
                  " last_seen_at, last_checked_at) VALUES (?,?,?,?,?,?,?,?,?)",
                  (pid, f"https://ornekbagis.com{path}", path, "blog_article", "redirect", 308, now, now, now))


def test_canli_durum_eslestirme(client: TestClient, svc: Services, site: tuple[int, Path]) -> None:
    pid, repo = site
    client.post(f"/api/blog/{pid}/publish", json={"slugs": ["adina-bagis", "aile"], "confirm": True})
    _git(repo, "commit", "-am", "yayin")
    # Sonradan eklenen, sonunda eğik çizgili 308 kopyası çalışan sayfanın önüne geçmez.
    _page(svc, pid, "/blog/adina-bagis", 200, {"word_count": 10})
    _redirect_page(svc, pid, "/blog/adina-bagis/")
    # Geçici sunucu hatası "canlıda yok" sayılmaz.
    _page(svc, pid, "/blog/aile", 502)
    states = {p["slug"]: p["state"] for p in client.get(f"/api/blog/{pid}/posts").json()["posts"]}
    assert states == {"adina-bagis": "live", "aile": "live_error"}


def test_site_karti_ile_site_sayfasi_ayni_sayilari_verir(client: TestClient, svc: Services,
                                                       site: tuple[int, Path]) -> None:
    pid, repo = site
    client.post(f"/api/blog/{pid}/publish", json={"slugs": ["adina-bagis"], "confirm": True})
    _git(repo, "commit", "-am", "yayin")
    _page(svc, pid, "/blog/adina-bagis", 200, {"word_count": 10})
    _redirect_page(svc, pid, "/blog/adina-bagis/")
    _page(svc, pid, "/blog/baska-sayfa", 200)          # kaynakta olmayan canlı sayfa listeye girmez
    body = client.get(f"/api/blog/{pid}/posts").json()
    card = next(o for o in client.get("/api/blog/overview").json() if o["project_id"] == pid)
    assert card["counts"] == body["counts"]
    for key, n in body["counts"].items():
        if key == "all":
            assert n == len(body["posts"])
        elif key == "published":
            assert n == sum(1 for x in body["posts"] if x["status"] == "published")
        else:
            assert n == sum(1 for x in body["posts"] if key in x["flags"]), key
    assert body["counts"]["all"] == 2 and body["counts"]["live"] == 1 and body["counts"]["draft"] == 1


def test_veritabanli_site_karti_yonlendirmeleri_saymaz(client: TestClient, svc: Services) -> None:
    pid = svc.projects.create({"name": "Örnek Gezi", "primary_domain": "ornekbagis.com"})["id"]
    _page(svc, pid, "/blog/a", 200, {"word_count": 900})
    _page(svc, pid, "/blog/b", 200, {"word_count": 300})
    _redirect_page(svc, pid, "/blog/eski")
    body = client.get(f"/api/blog/{pid}/posts").json()
    card = next(o for o in client.get("/api/blog/overview").json() if o["project_id"] == pid)
    assert body["source"]["adapter"] == "crawl_only" and card["drafts_visible"] is False
    assert card["counts"] == body["counts"]
    assert body["counts"]["all"] == 2 and body["counts"]["live"] == 2 and body["counts"]["short"] == 1


def test_filtre_gruplari() -> None:
    from pcc.blog.service import post_flags

    base = {"status": "published", "state": "unchecked", "source": None, "live": None}
    assert post_flags(base) == ["unchecked"]                  # ölçülmemiş değer sorunlu sayılmaz
    src = {"word_count": 300, "image_count": 0, "images_missing_alt": None, "images_missing_file": 0,
           "broken_links": 0}
    flags = post_flags({**base, "state": "live", "source": src, "live": {"inlinks": 0, "broken_links": 2}})
    assert flags == ["live", "broken", "images", "short", "orphan", "problem"]
    assert "missing_live" in post_flags({**base, "state": "live_error"})
    assert post_flags({**base, "status": "draft", "state": "draft"}) == ["draft"]


def test_saatsiz_tarih_turkiye_gunuyle_karsilastirilir() -> None:
    """Türkiye'de 00:00-03:00 arası yapılan canlı kontrol, aynı günün yayın tarihi yüzünden eski sayılmaz."""
    from datetime import UTC, datetime

    from pcc.blog.service import _after

    gece = datetime(2026, 10, 15, 21, 5, tzinfo=UTC)          # Türkiye saatiyle 16 Ekim 00:05
    assert not _after("2026-10-16", gece)
    assert not _after("2026-10-16T00:00:00.000Z", gece)       # PCC'nin yazdığı gece yarısı damgası da gündür
    assert _after("2026-10-17", gece)
    assert _after("2026-10-16T08:30:00Z", gece)               # saatli damga tam karşılaştırılır
    assert not _after("bozuk", gece)


def test_sitede_duz_metin_gosterilen_baglanti_kirik_sayilmaz(client: TestClient, svc: Services,
                                                            site: tuple[int, Path]) -> None:
    """adina-bagis kaynakta yayında olmayan /blog/kurban-vekaleti'ne bağlanır; site bunu düz metin gösterir."""
    pid, repo = site
    client.post(f"/api/blog/{pid}/publish", json={"slugs": ["adina-bagis"], "confirm": True})
    _git(repo, "commit", "-am", "yayin")
    client.post(f"/api/blog/{pid}/refresh")
    src = lambda: next(p for p in client.get(f"/api/blog/{pid}/posts").json()["posts"]  # noqa: E731
                       if p["slug"] == "adina-bagis")["source"]
    assert src()["broken_uncertain"] == 1 and src()["pending_links"] == 0     # canlı ölçülmedi: sınıf korunur
    page_id = _page(svc, pid, "/blog/adina-bagis", 200, {"word_count": 10})
    assert src()["broken_uncertain"] == 0 and src()["pending_links"] == 1     # canlı sayfada bağlantı yok
    detail = client.get(f"/api/blog/{pid}/posts/adina-bagis").json()
    assert [(b["target"], b["pending"]) for b in detail["analysis"]["broken_links"]] == [
        ("/blog/kurban-vekaleti", True)]
    # Site bağlantıyı gerçekten veriyorsa bekleyen değildir.
    with svc.db.tx() as c:
        c.execute("INSERT INTO links(project_id, source_page_id, target_url, internal, in_content)"
                  " VALUES (?,?,?,1,1)", (pid, page_id, "https://ornekbagis.com/blog/kurban-vekaleti/"))
    assert src()["broken_uncertain"] == 1 and src()["pending_links"] == 0


def test_gecici_sunucu_hatasi_kirik_baglanti_sayilmaz_ve_yeniden_denenir(client: TestClient, svc: Services,
                                                                        site: tuple[int, Path]) -> None:
    pid, repo = site
    client.post(f"/api/blog/{pid}/publish", json={"slugs": ["adina-bagis", "aile"], "confirm": True})
    _git(repo, "commit", "-am", "yayin")
    page_id = _page(svc, pid, "/blog/adina-bagis", 200, {"word_count": 10})
    hata = _page(svc, pid, "/blog/aile", 502)
    with svc.db.tx() as c:
        c.execute("INSERT INTO links(project_id, source_page_id, target_url, target_page_id, internal, in_content)"
                  " VALUES (?,?,?,?,1,1)", (pid, page_id, "https://ornekbagis.com/blog/aile", hata))
        # Kayıt yayına almadan sonra kontrol edilmiş gibi olsun: yalnız durum yüzünden seçilmeli.
        c.execute("UPDATE blog_publish_log SET created_at='2000-01-01T00:00:00.000Z'")
    posts = {p["slug"]: p for p in client.get(f"/api/blog/{pid}/posts").json()["posts"]}
    assert posts["adina-bagis"]["live"]["broken_links"] == 0
    assert "broken" not in posts["adina-bagis"]["flags"]
    assert posts["aile"]["state"] == "live_error"
    urls = svc.blog._live_targets(pid, everything=False)
    assert urls == ["https://ornekbagis.com/blog/aile"]


def test_veritabanli_site_kaldirilan_yazi_ve_dil_kopyalari(client: TestClient, svc: Services) -> None:
    pid = svc.projects.create({"name": "Örnek Gezi", "primary_domain": "ornekbagis.com"})["id"]
    _page(svc, pid, "/en/blog/a", 200, {"word_count": 900, "title": "A (en)"})
    _page(svc, pid, "/blog/a", 200, {"word_count": 900, "title": "A"})
    gone = _page(svc, pid, "/blog/eski", 410)
    with svc.db.tx() as c:
        c.execute("UPDATE pages SET state='removed' WHERE id=?", (gone,))
    body = client.get(f"/api/blog/{pid}/posts").json()
    assert sorted(p["slug"] for p in body["posts"]) == ["a", "en/blog/a"]     # kaldırılan listelenmez, ad benzersiz
    assert body["counts"]["problem"] == 0 and body["counts"]["missing_live"] == 0
    assert client.get(f"/api/blog/{pid}/posts/a").json()["title"] == "A"
    assert client.get(f"/api/blog/{pid}/posts/en%2Fblog%2Fa").json()["title"] == "A (en)"
    assert client.get(f"/api/blog/{pid}/posts/eski").json()["state"] == "removed"


EKSIK = ("export const tenthBatchPosts = [\n  {\n    slug: 'yeni-taslak',\n    draft: true,\n"
         "    title: 'Yeni Taslak مكة',\n    date: '2026-10-22',\n  },\n]\n")


@pytest.mark.parametrize("mode", ["auto", "manual"])
def test_sonradan_eklenen_kaynak_dosyasi_taramaya_girer(client: TestClient, svc: Services, tmp_path: Path,
                                                         mode: str) -> None:
    """Örnek Vize: algılamadan sonra eklenen `blog-posts-*.ts` dosyası listede donmamalı (15 taslak
    görünmüyordu). Elle seçilmiş biçimde de dosya listesi tazelenir."""
    from test_blog_sources import _vize_repo

    repo = _vize_repo(tmp_path / "vize")
    _git(repo, "init", "-b", "main")
    pid = svc.projects.create({"name": "Vize", "primary_domain": "ornekvize.com"})["id"]
    svc.projects.update(pid, {"local_repo_path": str(repo)})
    if mode == "manual":
        assert client.put(f"/api/blog/{pid}/source", json={"adapter": "ts_array"}).status_code == 200
    assert svc.blog.scan(pid)["posts"] == 3
    (repo / "src" / "lib" / "blog-posts-eksik-2026-10.ts").write_bytes(EKSIK.encode("utf-8"))
    assert svc.blog.scan(pid)["posts"] == 4
    ov = {o["project_id"]: o for o in client.get("/api/blog/overview").json()}
    assert ov[pid]["counts"]["draft"] == 3 and ov[pid]["counts"]["published"] == 1
    assert svc.blog.source(pid)["mode"] == mode


def test_arka_plan_taramasi_acilista_ve_saatte_bir(svc: Services, site: tuple[int, Path],
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    """Blog sayıları açılışta ve saatte bir kendiliğinden güncellenir (ağ yok, canlı kontrol kuyruğa alınmaz)."""
    pid, _ = site
    svc.scheduler.ensure_defaults()
    plan = next(s for s in svc.scheduler.list() if s["key"] == "blog.scan_all")
    assert plan["interval_s"] == 3600 and plan["enabled"] == 1
    with svc.db.tx() as c:
        c.execute("UPDATE schedules SET next_run_at='2999-01-01T00:00:00.000Z' WHERE key='blog.scan_all'")
    svc.scheduler.schedule_startup_runs()
    plan = next(s for s in svc.scheduler.list() if s["key"] == "blog.scan_all")
    assert plan["next_run_at"] < "2100"                      # açılışta kayıtlı zaman beklenmez
    with svc.db.tx() as c:
        c.execute("UPDATE schedules SET next_run_at='2000-01-01T00:00:00.000Z' WHERE key='blog.scan_all'")
    job_id = svc.scheduler.run_due()[0]
    assert svc.queue.get(job_id)["kind"] == "blog.scan_all"
    from pcc.jobs.context import JobContext

    events: list[str] = []
    monkeypatch.setattr(svc.bus, "publish", lambda type_, data=None: events.append(type_))
    job = svc.db.one("SELECT * FROM jobs WHERE id=?", (job_id,))
    res = svc.registry.get("blog.scan_all").handler(JobContext(svc, job))
    assert res["errors"] == 0 and {r["project_id"]: r["posts"] for r in res["results"]}[pid] == 2
    assert svc.db.scalar("SELECT count(*) FROM blog_posts WHERE project_id=? AND status='draft'", (pid,)) == 2
    assert not svc.db.scalar("SELECT count(*) FROM jobs WHERE kind='crawl.pages'")   # ağ işi açılmaz
    assert "blog.refreshed" in events
