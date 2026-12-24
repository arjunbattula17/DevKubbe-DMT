# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""SQLite erişim katmanı.

- WAL kipi, synchronous=NORMAL, foreign_keys=ON, busy_timeout=10 sn.
- Her thread kendi bağlantısını kullanır (thread-local); thread bitince bağlantısı kapanır.
- Her yazma `BEGIN IMMEDIATE` ile başlar: WAL kipinde okuyup sonra yazmaya çalışan bir
  işlem SQLITE_BUSY_SNAPSHOT ile hemen düşer; IMMEDIATE kilidi baştan alır.
- Ağ çağrısı sırasında asla yazma işlemi açık tutulmaz (çağıranın sorumluluğu).
"""

from __future__ import annotations

import sqlite3
import threading
import weakref
from collections.abc import Iterator, Sequence
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any

from pcc.i18n import tr_collate


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


class _Handle:
    """Thread'in bağlantısı. Tek güçlü başvuru thread-local'dadır: thread bitince nesne yok olur ve bağlantı kapanır.

    API iş parçacıkları 10 sn boş kalınca sonlanır; bağlantıları açık kalırsa her biri ~2 MB sayfa önbelleği tutar ve
    sunucu saatler içinde bellek sınırına dayanır (2026-12-22: 13 thread, 1072 açık bağlantı).
    """

    __slots__ = ("__weakref__", "conn")

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def close(self) -> None:
        with suppress(Exception):  # kapanışta hata önemsiz
            self.conn.close()

    __del__ = close


class Database:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._local = threading.local()
        self._all: weakref.WeakSet[_Handle] = weakref.WeakSet()
        self._all_lock = threading.Lock()
        self._write_lock = threading.RLock()

    # --- bağlantılar -------------------------------------------------------------------------
    def _open(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10, isolation_level=None, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        # Sorgularda `ORDER BY name COLLATE TR`: Türkçe alfabe sırası. Şemada kullanılmaz; veritabanı dosyası
        # bu sıralamayı bilmeyen araçlarla da açılabilir kalır.
        conn.create_collation("TR", tr_collate)
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=10000")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def conn(self) -> sqlite3.Connection:
        h = getattr(self._local, "handle", None)
        if h is None:
            h = _Handle(self._open())
            with self._all_lock:
                self._all.add(h)
            self._local.handle = h
            self._local.depth = 0
        return h.conn

    def open_count(self) -> int:
        with self._all_lock:
            return len(self._all)

    def init(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        mode = self.conn().execute("PRAGMA journal_mode=WAL").fetchone()[0]
        if str(mode).lower() != "wal":
            raise RuntimeError(f"Veritabanı WAL kipine alınamadı (kip: {mode})")

    def close_all(self) -> None:
        with self._all_lock:
            handles, self._all = list(self._all), weakref.WeakSet()
        for h in handles:
            h.close()
        self._local = threading.local()

    # --- işlemler ----------------------------------------------------------------------------
    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        """Yazma işlemi. İç içe çağrılar dıştaki işleme katılır."""
        c = self.conn()
        depth = getattr(self._local, "depth", 0)
        if depth > 0:
            self._local.depth = depth + 1
            try:
                yield c
            finally:
                self._local.depth -= 1
            return
        with self._write_lock:
            c.execute("BEGIN IMMEDIATE")
            self._local.depth = 1
            try:
                yield c
            except BaseException:
                c.execute("ROLLBACK")
                raise
            else:
                c.execute("COMMIT")
            finally:
                self._local.depth = 0

    def query(self, sql: str, params: Sequence[Any] | dict = ()) -> list[dict[str, Any]]:
        return [dict(r) for r in self.conn().execute(sql, params).fetchall()]

    def one(self, sql: str, params: Sequence[Any] | dict = ()) -> dict[str, Any] | None:
        return row_to_dict(self.conn().execute(sql, params).fetchone())

    def scalar(self, sql: str, params: Sequence[Any] | dict = ()) -> Any:
        row = self.conn().execute(sql, params).fetchone()
        return row[0] if row is not None else None

    def checkpoint(self) -> None:
        self.conn().execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def user_table_count(self) -> int:
        return int(self.scalar(
            "SELECT count(*) FROM sqlite_master WHERE type='table' "
            "AND name NOT LIKE 'sqlite_%' AND name <> 'schema_migrations'"
        ) or 0)
