# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Bağlantı ömrü: biten thread'in bağlantısı açık kalmaz (sunucuda bellek sızıntısı, 2026-12-22)."""

from __future__ import annotations

import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from pcc.db.database import Database


@pytest.fixture
def db(tmp_path):
    d = Database(tmp_path / "t.db")
    d.init()
    with d.tx() as c:
        c.execute("CREATE TABLE t (n INTEGER)")
    yield d
    d.close_all()


def test_biten_threadin_baglantisi_kapanir(db):
    seen = []

    def work(n):
        with db.tx() as c:
            c.execute("INSERT INTO t VALUES (?)", (n,))
        seen.append(db.conn())

    for n in range(30):
        t = threading.Thread(target=work, args=(n,))
        t.start()
        t.join()
    assert db.scalar("SELECT count(*) FROM t") == 30
    assert db.open_count() == 1  # yalnız bu thread
    for conn in seen:
        with pytest.raises(sqlite3.ProgrammingError):
            conn.execute("SELECT 1")


def test_havuz_kapaninca_baglantilar_kapanir(db):
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert list(pool.map(lambda n: db.scalar("SELECT ?", (n,)), range(40))) == list(range(40))
    assert db.open_count() == 1


def test_yasayan_thread_ayni_baglantiyi_kullanir(db):
    assert db.conn() is db.conn()
    db.close_all()
    assert db.open_count() == 0
    assert db.scalar("SELECT 1") == 1  # kapanıştan sonra yeniden açılır
