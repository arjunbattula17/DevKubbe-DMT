# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Kurulum profili: kişiye/kuruluma özel varsayılanlar koddan ayrı, isteğe bağlı bir YAML/JSON dosyasında durur.

Dosya `PCC_PROFILE` ortam değişkeninin gösterdiği yolda ya da veri kökündeki `profile.yaml`'dadır; yoksa profil
boştur ve genel varsayılanlar (`settings.DEFAULTS`) geçerlidir. Öncelik: veritabanındaki ayar > profil > DEFAULTS.

Biçim:

    settings:                     # DEFAULTS'taki anahtarlar; değer aynı doğrulamadan geçer
      discovery.roots: ["D:/projeler"]
    radar:
      presets:                    # proje kısa adı → hazır Gündem Radarı ayarı (yalnız sunucuda, bir kez yazılır)
        blog:
          focus: "Sitenin odağı"
          keywords: ["kelime", "öbek"]

Dosya okunamazsa ya da biçimi bozuksa uygulama açılır, profil boş sayılır ve hata `error` alanında görünür
(uydurma değer kullanılmaz).
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

FILE_NAME = "profile.yaml"
ENV = "PCC_PROFILE"
MAX_PRESETS = 200


@dataclass(frozen=True)
class Profile:
    path: Path | None = None
    settings: dict[str, Any] = field(default_factory=dict)
    radar_presets: dict[str, dict[str, Any]] = field(default_factory=dict)
    error: str | None = None

    def summary(self) -> dict[str, Any]:
        return {"path": str(self.path) if self.path else None, "loaded": self.path is not None and not self.error,
                "settings": sorted(self.settings), "radar_presets": sorted(self.radar_presets), "error": self.error}


EMPTY = Profile()


def profile_path(root: Path) -> Path:
    env = os.environ.get(ENV, "").strip()
    return Path(env) if env else root / FILE_NAME


def _presets(raw: Any) -> dict[str, dict[str, Any]]:
    if raw is None:
        return {}
    if not isinstance(raw, dict) or len(raw) > MAX_PRESETS:
        raise ValueError("radar.presets proje kısa adı → ayar eşlemesi olmalı")
    out: dict[str, dict[str, Any]] = {}
    for slug, item in raw.items():
        if not isinstance(slug, str) or not isinstance(item, dict):
            raise ValueError("radar.presets içinde her öğe {focus, keywords} olmalı")
        focus = item.get("focus", "")
        keywords = item.get("keywords", [])
        if not isinstance(focus, str) or not isinstance(keywords, list) or \
                not all(isinstance(k, str) for k in keywords):
            raise ValueError(f"radar.presets.{slug}: focus metin, keywords metin listesi olmalı")
        out[slug] = {"focus": focus, "keywords": tuple(keywords)}
    return out


def parse(text: str, fmt: str, path: Path | None = None) -> Profile:
    from pcc.settings import validate_value
    from pcc.strategy.schema import load_text

    data = load_text(text, fmt) or {}
    if not isinstance(data, dict):
        raise ValueError("profil bir eşleme (anahtar: değer) olmalı")
    unknown = set(data) - {"settings", "radar"}
    if unknown:
        raise ValueError(f"bilinmeyen profil bölümü: {', '.join(sorted(unknown))}")
    raw_settings = data.get("settings") or {}
    if not isinstance(raw_settings, dict):
        raise ValueError("settings bir eşleme olmalı")
    settings = {str(k): validate_value(str(k), v) for k, v in raw_settings.items()}
    radar = data.get("radar") or {}
    if not isinstance(radar, dict):
        raise ValueError("radar bir eşleme olmalı")
    return Profile(path=path, settings=settings, radar_presets=_presets(radar.get("presets")))


def load(root: Path) -> Profile:
    path = profile_path(root)
    if not path.is_file():
        return EMPTY
    try:
        fmt = "json" if path.suffix.lower() == ".json" else "yaml"
        return parse(path.read_text(encoding="utf-8-sig"), fmt, path)
    except Exception as exc:
        message = getattr(exc, "errors", None)
        text = "; ".join(f"{e.get('path')}: {e.get('message')}" for e in message) if isinstance(message, list) \
            else str(exc)
        log.warning("Profil okunamadı (%s): %s", path, text)
        return Profile(path=path, error=text)
