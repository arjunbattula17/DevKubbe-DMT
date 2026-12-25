# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 93: hızlı kurulum — sunucu anahtarı ilk açılışta veri birimine üretilir (yalnız PCC_SECRET_KEY_AUTO=1);
compose dosyaları ve kurulum belgesi koddaki adlarla uyuşur."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest

from pcc import i18n
from pcc.crypto import CryptoError, load_server_key

ROOT = Path(__file__).resolve().parents[2]


def _repo_text(name: str) -> str:
    path = ROOT / name
    if not path.is_file():
        pytest.skip("depo kökü bu ortamda yok (Linux test imajına yalnız core/ kopyalanır)")
    return path.read_text(encoding="utf-8")


def test_anahtar_kendiliginden_uretilir_ve_sonra_ayni_okunur(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    key_file = tmp_path / "veri" / "secret.key"
    monkeypatch.delenv("PCC_SECRET_KEY", raising=False)
    monkeypatch.setenv("PCC_SECRET_KEY_FILE", str(key_file))
    monkeypatch.setenv("PCC_SECRET_KEY_AUTO", "1")
    first = load_server_key()
    assert len(first) == 32 and key_file.is_file()
    if os.name != "nt":
        assert key_file.stat().st_mode & 0o777 == 0o600
    assert load_server_key() == first  # ikinci açılış aynı anahtarı okur, yenisini üretmez


def test_otomatik_kapaliyken_anahtar_uretilmez(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    key_file = tmp_path / "secret.key"
    monkeypatch.delenv("PCC_SECRET_KEY", raising=False)
    monkeypatch.delenv("PCC_SECRET_KEY_AUTO", raising=False)
    monkeypatch.setenv("PCC_SECRET_KEY_FILE", str(key_file))
    with pytest.raises(CryptoError):
        load_server_key()
    assert not key_file.exists()


def test_quickstart_compose_guvenli_varsayilanlar() -> None:
    text = _repo_text("docker-compose.quickstart.yml")
    assert '"127.0.0.1:${DEVKUBBE_PORT:-8080}:8080"' in text  # yalnız bu bilgisayardan erişilir
    assert "PCC_PUBLIC_URL: ${PCC_PUBLIC_URL:-http://localhost:${DEVKUBBE_PORT:-8080}}" in text  # adres portu izler
    for name in ("PCC_ALLOWED_HOSTS", "PCC_ALLOWED_ORIGINS", "PCC_LANG"):
        assert f"      {name}: ${{{name}:-}}\n" in text
    assert "PCC_SECRET_KEY_AUTO" in text and "read_only: true" in text
    assert "\n      PCC_WEB_DIR" not in text  # tarayıcı arayüzü varsayılan kapalı


def test_uretim_compose_istege_bagli_degiskenleri_gecirir() -> None:
    text = _repo_text("docker-compose.yml")
    for name in ("PCC_ALLOWED_ORIGINS", "PCC_ALLOWED_HOSTS", "PCC_WEB_DIR", "PCC_EGRESS_ALLOW", "PCC_SECRET_KEY",
                 "PCC_SECRET_KEY_FILE", "PCC_UPDATES_DIR", "PCC_LANG"):
        assert f"      {name}: ${{{name}:-}}\n" in text  # boş değer verilmemiş sayılır (test_cli_lang.py)
    # Coolify açıklamalı `${X:?metin}` biçimini bozuyor: yalnız kısa biçim kullanılır
    values = [line.split("#")[0] for line in text.splitlines()]
    assert [v.strip() for v in values if ":?" in v] == ["PCC_PUBLIC_URL: ${PCC_PUBLIC_URL:?}"]


def test_belgede_alintilanan_hatalar_programin_yazdigi_metinlerdir() -> None:
    guide = _repo_text("docs/self-hosting.md")
    table = guide.split("## Troubleshooting", 1)[1]
    symptoms = [row.split(" | ")[0] for row in table.splitlines() if row.startswith("| ")]
    quoted = [q for cell in symptoms for q in re.findall(r'"([^"]+)"', cell)]
    assert len(quoted) >= 8
    english = list(json.loads(i18n.CATALOG_PATH.read_text(encoding="utf-8")).values())
    for text in quoted:
        assert any(text in value for value in english), text
    for name in re.findall(r"^\| `(PCC_[A-Z_]+)`", guide, flags=re.M):
        assert any(name in p.read_text(encoding="utf-8") for p in (ROOT / "core" / "src" / "pcc").glob("*.py")), name
