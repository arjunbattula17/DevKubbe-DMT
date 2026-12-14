# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 18: Otomatik Güncelleme/Paketleme — sürüm numaraları tek kaynaktan senkron.

Düzeltme notu (2026-10-14): tauri-plugin-updater 2.x, `plugins.updater` anahtarı tauri.conf.json'da
hiç yoksa `Config` (Option değil) içine `null` deserialize etmeye çalışıp uygulamayı açılışta
PANIC ile çöktürüyordu (cargo check/test bunu yakalamaz, yalnız gerçek çalıştırmada görülür).

Faz 52 (2026-10-31): güncelleyici açıldı — paketler PCC'nin kendi anahtarıyla imzalanır, PCC sunucusundan
oturumla indirilir (bkz. docs/phases/faz-52.md)."""

import base64
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
# Sunucu test imajında (CI) yalnız core/ kopyalanır; sürüm senkronunu orada CI'ın ayrı adımı denetler.
pytestmark = pytest.mark.skipif(not (ROOT / "package.json").exists(), reason="depo kökü yok (yalnız core/ kopyası)")


def _cargo_version(text: str) -> str:
    m = re.search(r'(?m)^version\s*=\s*"([^"]+)"', text)
    assert m, "Cargo.toml içinde [package] version bulunamadı"
    return m.group(1)


def test_surum_numaralari_tek_kaynaktan_senkron() -> None:
    root_version = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]
    desktop_version = json.loads((ROOT / "apps/desktop/package.json").read_text(encoding="utf-8"))["version"]
    tauri_version = json.loads((ROOT / "apps/desktop/src-tauri/tauri.conf.json").read_text(encoding="utf-8"))["version"]
    cargo_version = _cargo_version((ROOT / "apps/desktop/src-tauri/Cargo.toml").read_text(encoding="utf-8"))
    assert root_version == desktop_version == tauri_version == cargo_version


def test_updater_imzali_ve_yalniz_kabuktan() -> None:
    """Faz 52: güncelleyici açık ama yalnız imzalı paket kurar. Sunucu adresi ve oturum çalışma anında kabukta
    (src-tauri update.rs) verilir; arayüz updater JS API'sini çağırmaz (oturum belirteci JS'e geçmeden indirilir)."""
    conf = json.loads((ROOT / "apps/desktop/src-tauri/tauri.conf.json").read_text(encoding="utf-8"))
    updater = conf.get("plugins", {}).get("updater")
    assert updater is not None, (
        "tauri-plugin-updater 2.x, plugins.updater anahtarı hiç yoksa Config'e null deserialize "
        "etmeye çalışıp uygulamayı açılışta çökertir"
    )
    assert updater["endpoints"] == [], "adres sabit yazılmaz; bağlanılan PCC sunucusundan çalışma anında gelir"
    pub = base64.b64decode(updater["pubkey"]).decode("ascii")
    assert pub.startswith("untrusted comment: minisign public key"), "imza doğrulaması için genel anahtar gerekli"
    assert conf["bundle"].get("createUpdaterArtifacts") is True, "derleme .sig imzasını üretmeli"
    assert updater.get("requireSignedVersion") is True, "eski imzalı paket yeni sürüm diye sunulamamalı"
    assert updater.get("requireSignedVersion") is True, "eski imzalı paket yeni sürüm diye sunulamamalı"

    for f in (ROOT / "apps/desktop/src").rglob("*.ts*"):
        text = f.read_text(encoding="utf-8")
        assert "plugin-updater" not in text, f"{f}: arayüz updater JS API'sini çağırmamalı (kabuk komutu kullanılır)"

    rust = (ROOT / "apps/desktop/src-tauri/src/update.rs").read_text(encoding="utf-8")
    assert "/api/updates/tauri/" in rust and "Authorization" in rust and "sidecar::stop" in rust


def test_saglik_motor_bayraklari_hepsi_kapali() -> None:
    from pcc.claude.clone import REAL_CLONING_ENABLED
    from pcc.indexnow.client import REAL_INDEXNOW_ENABLED
    from pcc.performance.client import REAL_PSI_ENABLED

    # Faz 19: Search Console artık bayrakla değil, kullanıcının PCC içinde Google'a girişiyle açılır
    # (test_indexing.py: giriş yoksa DisabledGscClient).
    assert REAL_INDEXNOW_ENABLED is False
    assert REAL_PSI_ENABLED is False
    assert REAL_CLONING_ENABLED is False
