# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Örnek veri betiği (README'nin denemesi ve ekran görüntüleri): kurulur, sayfaları doldurur, istek planlamaz."""

import sqlite3
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
if not (SCRIPTS / "demo_data.py").is_file():
    pytest.skip("depo kökündeki betikler bu imajda yok", allow_module_level=True)
sys.path.insert(0, str(SCRIPTS))

import demo_data  # noqa: E402


def test_ornek_veri_kurulur(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(demo_data, "SITES", demo_data.SITES[1:3])
    monkeypatch.setattr(demo_data, "inbox", lambda svc, pids: None)   # mesajlar altı siteye dağıtılır
    root = tmp_path / "ornek"
    monkeypatch.setattr(sys, "argv", ["demo_data.py", str(root), "--lang", "tr"])
    assert demo_data.main() == 0
    con = sqlite3.connect(root / "data" / "pcc.db")
    try:
        tables = ("projects", "findings", "gsc_site_totals", "blog_posts", "calendar_items", "app_store_listings",
                  "coolify_deployments")
        count = {t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in tables}
        assert count["projects"] == 2 and all(count.values()), count
        assert con.execute("SELECT count(*) FROM schedules WHERE enabled=1").fetchone()[0] == 0
        hosts = [r[0] for r in con.execute("SELECT primary_domain FROM projects")]
        assert all(h.endswith(".example") for h in hosts)
    finally:
        con.close()
    assert demo_data.main() == 1   # dolu klasörün üstüne yazmaz
