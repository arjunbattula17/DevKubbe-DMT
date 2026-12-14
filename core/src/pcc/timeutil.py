# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Zaman yardımcıları. Veritabanındaki tüm zaman damgaları UTC ISO 8601 ('Z' ekli) tutulur."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def utcnow() -> datetime:
    return datetime.now(UTC)


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def now_iso() -> str:
    return iso(utcnow())


def parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def in_seconds(seconds: float) -> str:
    return iso(utcnow() + timedelta(seconds=seconds))


def file_stamp() -> str:
    """Dosya adlarında kullanılan, sıralanabilir UTC damgası (milisaniyeli): 20261001-072310-123."""
    return utcnow().strftime("%Y%m%d-%H%M%S-%f")[:-3]


def unique_path(directory, prefix: str, suffix: str = ".db"):
    """Aynı milisaniyede bile çakışmayan dosya yolu üretir (mevcut dosyanın üzerine asla yazılmaz)."""
    from pathlib import Path

    base = Path(directory)
    candidate = base / f"{prefix}{file_stamp()}{suffix}"
    n = 1
    while candidate.exists():
        candidate = base / f"{prefix}{file_stamp()}-{n}{suffix}"
        n += 1
    return candidate


# --- Yerel saat (`app.timezone`) --------------------------------------------------------------------------------
# Zamanlanmış işler (gece taraması, sessiz saatler, günlük raporlar) ve "bugün" bu saat dilimine göredir. Adlar
# (`TR_TZ`, `tr_now`, `next_tr_time`, `tr_window`) tarihsel olarak kalır; içleri yapılandırılan dilimi kullanır.
def valid_timezone(name: str) -> bool:
    try:
        ZoneInfo(name)
    except (ValueError, KeyError, ZoneInfoNotFoundError):
        return False
    return True


def _system_zone() -> tzinfo:
    env = os.environ.get("TZ", "").strip()
    if env and valid_timezone(env):
        return ZoneInfo(env)
    local = datetime.now().astimezone().tzinfo
    return local if local is not None else UTC


class _LocalZone(tzinfo):
    """Yapılandırılabilir yerel saat dilimi: tüm çağrılar o anki dilime yönlendirilir."""

    def __init__(self) -> None:
        self._zone: tzinfo = _system_zone()
        self.name = ""

    def configure(self, name: str) -> None:
        self._zone = ZoneInfo(name) if name and valid_timezone(name) else _system_zone()
        self.name = name if name and valid_timezone(name) else ""

    @property
    def zone(self) -> tzinfo:
        return self._zone

    def utcoffset(self, dt: datetime | None) -> timedelta | None:
        return self._zone.utcoffset(None if dt is None else dt.replace(tzinfo=None))

    def dst(self, dt: datetime | None) -> timedelta | None:
        return self._zone.dst(None if dt is None else dt.replace(tzinfo=None))

    def tzname(self, dt: datetime | None) -> str | None:
        return self._zone.tzname(None if dt is None else dt.replace(tzinfo=None))

    def fromutc(self, dt: datetime) -> datetime:
        local = dt.replace(tzinfo=UTC).astimezone(self._zone)
        return local.replace(tzinfo=self)


LOCAL_TZ = _LocalZone()
TR_TZ = LOCAL_TZ  # eski ad; yerel saat dilimidir


def configure_timezone(name: str) -> None:
    LOCAL_TZ.configure(name)


def tr_now() -> datetime:
    return datetime.now(TR_TZ)


def parse_hhmm(value: str) -> tuple[int, int]:
    h, _, m = value.strip().partition(":")
    hour, minute = int(h), int(m or 0)
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(f"Geçersiz saat: {value}")
    return hour, minute


def next_tr_time(hhmm: str, after: datetime | None = None) -> datetime:
    """Yerel saatle bir sonraki HH:MM anı (UTC olarak)."""
    base = (after or utcnow()).astimezone(TR_TZ)
    hour, minute = parse_hhmm(hhmm)
    candidate = base.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate <= base:
        candidate += timedelta(days=1)
    return candidate.astimezone(UTC)


def tr_window(start: str, end: str, at: datetime | None = None) -> tuple[datetime, datetime] | None:
    """'at' anı yerel saatle [start, end) penceresindeyse (başlangıç, bitiş) döner (UTC); değilse None.
    Gece yarısını aşan pencere (ör. 23:00–05:00) desteklenir."""
    now = (at or utcnow()).astimezone(TR_TZ)
    sh, sm = parse_hhmm(start)
    eh, em = parse_hhmm(end)
    for day_offset in (0, -1):
        s = (now + timedelta(days=day_offset)).replace(hour=sh, minute=sm, second=0, microsecond=0)
        e = s.replace(hour=eh, minute=em)
        if e <= s:
            e += timedelta(days=1)
        if s <= now < e:
            return s.astimezone(UTC), e.astimezone(UTC)
    return None


# --- Pasifik saati (Google Search Console tarihleri bu dilimde döner; DST uygulanır) ------------------------
PACIFIC_TZ = ZoneInfo("America/Los_Angeles")


def pacific_date(at: datetime | None = None) -> str:
    """GSC satırlarının ait olduğu Pasifik takvim günü (YYYY-MM-DD). UTC'ye çevrilmez — GSC tarihleri
    zaten bu takvim gününe göredir, başka bir dilime çevirmek veriyi bir gün kaydırır."""
    return (at or utcnow()).astimezone(PACIFIC_TZ).date().isoformat()


def pacific_minute_bucket(at: datetime | None = None) -> str:
    """URL Denetimi kota defterinde dakika sayacı anahtarı (Pasifik saatiyle, dakika çözünürlüğünde)."""
    return (at or utcnow()).astimezone(PACIFIC_TZ).strftime("%Y-%m-%dT%H:%M")
