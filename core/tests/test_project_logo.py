# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Proje logosu (ana sayfa çekirdeği): depoda logo dosyası adına göre bulunur; üçüncü taraf logoları, boş yer
tutucular ve çok büyük dosyalar seçilmez; logosu olmayan proje listede yer almaz (uydurma görsel yok)."""

from __future__ import annotations

import base64
from pathlib import Path, PurePosixPath

from fastapi.testclient import TestClient

from pcc.projectlogo import find_logo, score_name
from pcc.services import Services

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 200
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><circle cx="5" cy="5" r="4"/></svg>'


def _write(root: Path, rel: str, data: bytes) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)


def test_puan_logo_favicondan_once_ucuncu_taraf_elenir() -> None:
    assert score_name(PurePosixPath("public/logo.svg")) > score_name(PurePosixPath("public/favicon.ico")) > 0
    assert score_name(PurePosixPath("public/images/partners/logo-tursab.png")) == 0
    assert score_name(PurePosixPath("src/assets/visa-logo.svg")) == 0
    assert score_name(PurePosixPath("src/components/Header.tsx")) == 0
    assert score_name(PurePosixPath("public/hero.jpg")) == 0


def test_klasorde_en_iyi_aday(tmp_path: Path) -> None:
    _write(tmp_path, "public/favicon.ico", PNG)
    _write(tmp_path, "public/logo.svg", SVG)
    _write(tmp_path, "public/referanslar/logo-firma.png", PNG)
    _write(tmp_path, "node_modules/pkg/logo.svg", SVG)
    assert find_logo(tmp_path) == tmp_path / "public" / "logo.svg"


def test_bos_yer_tutucu_ve_buyuk_dosya_secilmez(tmp_path: Path) -> None:
    _write(tmp_path, "public/logo.svg", b"")  # sunucu kopyasındaki boş yer tutucu
    _write(tmp_path, "public/logo-big.png", b"\0" * 1_200_000)
    assert find_logo(tmp_path) is None
    _write(tmp_path, "app/icon.png", PNG)
    assert find_logo(tmp_path) == tmp_path / "app" / "icon.png"


def test_api_logosu_olan_projeleri_dondurur(svc: Services, client: TestClient, tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _write(repo, "public/logo.svg", SVG)
    (repo / ".git").mkdir()
    with_logo = svc.projects.create({"name": "Örnek Seyahat", "primary_domain": "ornekseyahat.com"})["id"]
    svc.projects.update(with_logo, {"local_repo_path": str(repo)})
    empty = tmp_path / "bos"
    (empty / ".git").mkdir(parents=True)
    no_logo = svc.projects.create({"name": "Örnek Gezi", "primary_domain": "ornekgezi.com"})["id"]
    svc.projects.update(no_logo, {"local_repo_path": str(empty)})
    svc.projects.create({"name": "Reposuz", "primary_domain": "reposuz.com"})

    r = client.get("/api/project-logos")
    assert r.status_code == 200
    rows = r.json()
    assert [x["project_id"] for x in rows] == [with_logo]
    assert rows[0]["path"] == "public/logo.svg"
    assert rows[0]["mime"] == "image/svg+xml"
    assert base64.b64decode(rows[0]["data"]) == SVG


def test_logo_yok_sonucu_kisa_tutulur_logo_eklenince_gorunur(svc: Services, client: TestClient, tmp_path: Path,
                                                         monkeypatch) -> None:
    import pcc.projectlogo as pl

    repo = tmp_path / "repo2"
    (repo / ".git").mkdir(parents=True)
    pid = svc.projects.create({"name": "Sonradan", "primary_domain": "sonradan.com"})["id"]
    svc.projects.update(pid, {"local_repo_path": str(repo)})
    assert client.get("/api/project-logos").json() == []
    _write(repo, "public/logo.svg", SVG)
    assert client.get("/api/project-logos").json() == []  # "logo yok" kısa süre önbellekte
    monkeypatch.setattr(pl, "MISS_TTL", 0.0)
    assert [x["project_id"] for x in client.get("/api/project-logos").json()] == [pid]
