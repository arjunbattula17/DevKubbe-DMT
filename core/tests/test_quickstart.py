# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 93: hızlı kurulum — sunucu anahtarı ilk açılışta veri birimine üretilir (yalnız PCC_SECRET_KEY_AUTO=1)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from pcc.crypto import CryptoError, load_server_key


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
    path = Path(__file__).resolve().parents[2] / "docker-compose.quickstart.yml"
    if not path.is_file():
        pytest.skip("depo kökü bu ortamda yok (Linux test imajına yalnız core/ kopyalanır)")
    text = path.read_text(encoding="utf-8")
    assert '"127.0.0.1:${DEVKUBBE_PORT:-8080}:8080"' in text  # yalnız bu bilgisayardan erişilir
    assert "PCC_SECRET_KEY_AUTO" in text and "read_only: true" in text
    assert "\n      PCC_WEB_DIR" not in text  # tarayıcı arayüzü varsayılan kapalı
