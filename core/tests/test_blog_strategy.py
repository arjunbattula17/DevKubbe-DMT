# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 70: projenin tek makale stratejisi (MAKALE-STRATEJISI.md): zorunlu bölüm denetimi, doğrulama, atomik yazma +
yedek ve masaüstü API'si. "Makale yazdır" istemi bu dosyayı zorunlu okutur."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pcc.blog import strategy
from pcc.claude.package import build_article_prompt
from pcc.services import Services
from test_blog_api import _git


def full_text(site: str = "Örnek Site", words_per: int = 110) -> str:
    parts = [f"# {site} — Makale Stratejisi", "> Sürüm: 1 · Güncellendi: 2026-11-10 · Kaynak: GSC", ""]
    for title in strategy.SECTIONS:
        parts += [f"## {title}", "", " ".join(["kelime"] * words_per), ""]
    return "\n".join(parts)


def test_radar_kurali_konu_secimi_bolumunden() -> None:
    """Faz 71: Gündem Radarı değerlendirmesine yalnız "Konu seçimi ve öncelik" bölümündeki radar kuralı gider."""
    text = ("# S\n\n## Site ve hedef kitle\n\nGündem Radarı burada değil.\n\n## KONU SEÇİMİ VE ÖNCELİK\n\nGiriş.\n\n"
            "### Gündem Radarı haberinden makale\n- Resmî kaynak yoksa yazılmaz.\n\n\n\n"
            "- Geçici haber için yeni yazı açılmaz.\n"
            "\n## Makale yapısı\n\nYapı.\n")
    rules = strategy.radar_rules(text)
    assert rules is not None and rules.startswith("### Gündem Radarı haberinden makale")
    assert "Geçici haber" in rules and "\n\n\n" not in rules and "Yapı." not in rules and "Giriş." not in rules
    assert strategy.radar_rules(full_text()) is None      # bölüm var, radar kuralı yok
    assert strategy.radar_rules(None) is None
    long = text.replace("Geçici haber", "uzun " * 1000)
    assert len(strategy.radar_rules(long) or "") <= strategy.RADAR_RULES_MAX


def test_bolum_denetimi() -> None:
    chk = strategy.check(full_text())
    assert chk["quality"] == "tam" and chk["missing"] == [] and chk["updated"] == "2026-11-10"
    assert chk["words"] >= strategy.MIN_WORDS
    # Başlık eşleşmesi büyük/küçük harf ve Türkçe harf farkına bakmaz.
    folded = full_text().replace("## Görsel kuralları", "## GORSEL KURALLARI")
    assert strategy.check(folded)["missing"] == []
    short = strategy.check(full_text(words_per=10))
    assert short["quality"] == "eksik" and short["missing"] == []
    gone = strategy.check(full_text().replace("## Yasaklar", "## Başka"))
    assert gone["missing"] == ["Yasaklar"] and gone["quality"] == "eksik"


def test_dogrulama() -> None:
    assert strategy.validate("\ufeff# Başlık\r\nmetin") == "# Başlık\nmetin\n"
    for bad, msg in (("   ", "boş"), ("# a\x00", "geçersiz"), ("metin", "başlığıyla"),
                     ("# " + "a" * strategy.MAX_BYTES, "KB")):
        with pytest.raises(strategy.StrategyError, match=msg):
            strategy.validate(bad)


def test_yazma_yedek_ve_degismeyen(tmp_path: Path) -> None:
    repo = tmp_path / "site"
    repo.mkdir()
    out = strategy.write_local(repo, full_text(), backup_dir=tmp_path / "yedek")
    assert out["changed"] is True and out["backup"] is None
    assert (repo / strategy.FILENAME).read_bytes() == strategy.validate(full_text()).encode("utf-8")
    assert strategy.write_local(repo, full_text(), backup_dir=tmp_path / "yedek")["changed"] is False
    out = strategy.write_local(repo, full_text("Yeni"), backup_dir=tmp_path / "yedek")
    assert out["changed"] is True and out["backup"]
    assert (tmp_path / "yedek" / out["backup"]).read_text(encoding="utf-8").startswith("# Örnek Site")
    with pytest.raises(strategy.StrategyError, match="klasörü"):
        strategy.write_local(tmp_path / "yok", full_text(), backup_dir=tmp_path / "yedek")


def test_makale_istemi_stratejiyi_zorunlu_okutur() -> None:
    prompt = build_article_prompt("Örnek Gezi", {"title": "Yeni rota", "items": []}, {"action": "yeni"},
                                  adapter="ts_metadata", site="ornekgezi.com.tr")
    assert strategy.FILENAME in prompt and "docs/eski-stratejiler" in prompt
    assert "strateji yoksa Türkçe yaz" in prompt and "umre/hac" not in prompt
    assert "Görsel ekle" in prompt and "face, facial features" in prompt
    # Faz 71: haber aktarılmaz; strateji kuralı yazı açılmayacağını söylüyorsa dosyaya dokunulmaz, "uygun değil".
    assert "haber sitesi değildir" in prompt and "\"uygun değil\"" in prompt and "son dakika" in prompt
    fallback = build_article_prompt("Bireysel", {"title": "K", "items": []}, {"action": "yeni"}, adapter="crawl_only")
    assert "taslağın yerini ve biçimini yazıyorsa ona uy" in fallback


@pytest.fixture
def proj(svc: Services, tmp_path: Path) -> tuple[int, Path]:
    repo = tmp_path / "site"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    pid = svc.projects.create({"name": "Örnek", "primary_domain": "ornek.com"})["id"]
    svc.projects.update(pid, {"local_repo_path": str(repo)})
    return pid, repo


def test_api_masaustu(client: TestClient, svc: Services, proj: tuple[int, Path]) -> None:
    pid, repo = proj
    row = next(r for r in client.get("/api/blog-strategies").json() if r["project_id"] == pid)
    assert row["state"] == "yok" and row["can_edit"] is True and row["missing"] is None and "content" not in row
    one = client.get(f"/api/blog-strategies/{pid}").json()
    assert one["content"] is None and one["filename"] == strategy.FILENAME
    assert one["template"].startswith("# Örnek — Makale Stratejisi") and len(one["sections"]) == 12
    assert strategy.check(one["template"])["missing"] == []   # şablon tüm bölümleri içerir
    r = client.put(f"/api/blog-strategies/{pid}", json={"content": "başlıksız"})
    assert r.status_code == 400 and "başlığıyla" in r.json()["detail"]
    r = client.put(f"/api/blog-strategies/{pid}", json={"content": full_text()})
    assert r.status_code == 200, r.text
    assert (repo / strategy.FILENAME).is_file()
    row = next(r for r in client.get("/api/blog-strategies").json() if r["project_id"] == pid)
    assert row["state"] == "tam" and row["missing"] == 0 and row["updated"] == "2026-11-10"
    assert row["pending"] is False and row["source"] == "yerel"
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='blog.strategy'") == 1
    assert client.get("/api/blog-strategies/999999").status_code == 400
