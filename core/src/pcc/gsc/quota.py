# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""URL Denetimi kota defteri: SADECE SAYAÇ — bu fazda gerçek API çağrısı yapılmaz (bkz. client.py).

Google'ın yayınladığı sınırlar hesap geneli dakikada 600 / günde 2000'dir (mülk başına izlenir; gerçek
çağrı açılınca hesap geneli toplama da eklenmelidir). Günlük sayaç Pasifik takvim gününe göre sıfırlanır
(Google'ın kotası da öyle sıfırlanır); dakika sayacı için dilim önemsizdir, UTC dakikası kullanılır."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pcc.timeutil import now_iso, pacific_date, pacific_minute_bucket

if TYPE_CHECKING:
    from datetime import datetime

    from pcc.db.database import Database

DAILY_LIMIT = 2000
MINUTE_LIMIT = 600


class QuotaExceeded(RuntimeError):
    pass


def _daily_used(db: Database, property_: str, pdate: str) -> int:
    return int(db.scalar(
        "SELECT count FROM gsc_inspection_quota_daily WHERE property=? AND pacific_date=?",
        (property_, pdate),
    ) or 0)


def _minute_used(db: Database, property_: str, bucket: str) -> int:
    return int(db.scalar(
        "SELECT count FROM gsc_inspection_quota_minute WHERE property=? AND minute_bucket=?",
        (property_, bucket),
    ) or 0)


def remaining(db: Database, property_: str, at: datetime | None = None) -> dict[str, int]:
    pdate = pacific_date(at)
    bucket = pacific_minute_bucket(at)
    return {
        "daily_remaining": max(0, DAILY_LIMIT - _daily_used(db, property_, pdate)),
        "minute_remaining": max(0, MINUTE_LIMIT - _minute_used(db, property_, bucket)),
        "pacific_date": pdate,
    }


def reserve(db: Database, property_: str, n: int = 1, at: datetime | None = None) -> dict[str, int]:
    """`n` URL Denetimi hakkı ayırır (sayaçları artırır); limit aşılırsa hiçbir sayaç değişmeden hata verir."""
    if n <= 0:
        raise ValueError("n pozitif olmalı")
    pdate = pacific_date(at)
    bucket = pacific_minute_bucket(at)
    with db.tx() as c:
        daily_used = _daily_used(db, property_, pdate)
        minute_used = _minute_used(db, property_, bucket)
        if daily_used + n > DAILY_LIMIT:
            raise QuotaExceeded(f"Günlük URL Denetimi kotası dolu ({daily_used}/{DAILY_LIMIT})")
        if minute_used + n > MINUTE_LIMIT:
            raise QuotaExceeded(f"Dakikalık URL Denetimi kotası dolu ({minute_used}/{MINUTE_LIMIT})")
        now = now_iso()
        c.execute(
            "INSERT INTO gsc_inspection_quota_daily(property, pacific_date, count, updated_at)"
            " VALUES (?, ?, ?, ?) ON CONFLICT(property, pacific_date)"
            " DO UPDATE SET count=count+excluded.count, updated_at=excluded.updated_at",
            (property_, pdate, n, now),
        )
        c.execute(
            "INSERT INTO gsc_inspection_quota_minute(property, minute_bucket, count, updated_at)"
            " VALUES (?, ?, ?, ?) ON CONFLICT(property, minute_bucket)"
            " DO UPDATE SET count=count+excluded.count, updated_at=excluded.updated_at",
            (property_, bucket, n, now),
        )
        return {
            "daily_used": daily_used + n, "daily_remaining": max(0, DAILY_LIMIT - daily_used - n),
            "minute_used": minute_used + n, "minute_remaining": max(0, MINUTE_LIMIT - minute_used - n),
        }
