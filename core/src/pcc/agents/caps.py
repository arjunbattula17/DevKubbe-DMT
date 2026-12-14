# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Ajan yetenekleri (Faz 44).

- `repo:<proje-kısa-adı>`: projenin çalışma kopyası bu bilgisayarda (yol bilgisayara özel ayarda, sunucuda değil)
- `claude`: Claude CLI kurulu (her kişi kendi aboneliğiyle)
- `chrome-gsc`: Search Console'a (Faz 48b'den beri Play Console'a da) giriş yapılmış ortak Chrome profili (yalnız
  yöneticinin verdiği ajanda)
- `uitest`: Edge/Chrome ile UI testi
- `legacy-gsc`: eski gsc-panel verisi (Faz S)
- `ollama`: yerel yapay zekâ (Ollama) açık (Faz 69d, Gündem Radarı başlık çevirisi). Verilmesi gerekmez
  (`IMPLICIT`): yalnız metin çevirir, dosyaya/depoya/hesaba dokunmaz.

Ajanın kullanabileceği yetenek = bildirdiği ∩ verilen. Verilen liste kayıtta belirlenir; `repo:*` tüm projelerin
deposu anlamına gelir (yine de kişi yalnız görebildiği projelerin işini alır). Ajanın bildirdiği liste yetkiyi
genişletemez.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

REPO_PREFIX = "repo:"
REPO_ANY = "repo:*"
CLAUDE = "claude"
CHROME_GSC = "chrome-gsc"
UITEST = "uitest"
LEGACY_GSC = "legacy-gsc"
OLLAMA = "ollama"
KNOWN = (REPO_ANY, CLAUDE, UITEST, CHROME_GSC, LEGACY_GSC, OLLAMA)
# Kişinin kendi bilgisayarı için kendisinin verebildikleri; Google işleri ve eski veri yalnız yöneticinin kararıdır.
SELF_GRANTABLE = (REPO_ANY, CLAUDE, UITEST)
# Ayrıca verilmesi gerekmeyen, bilgisayarın bildirmesi yeten yetenekler (zararsız, yerel).
IMPLICIT = (OLLAMA,)
_SLUG = re.compile(r"[a-z0-9][a-z0-9._-]{0,99}")


def repo_cap(slug: str) -> str:
    return f"{REPO_PREFIX}{slug}"


def repo_slug(cap: str) -> str | None:
    if cap.startswith(REPO_PREFIX) and cap != REPO_ANY:
        slug = cap[len(REPO_PREFIX):]
        return slug if _SLUG.fullmatch(slug) else None
    return None


def valid(cap: str) -> bool:
    return cap in KNOWN or repo_slug(cap) is not None


def clean(caps: Iterable[str], *, limit: int = 300) -> list[str]:
    return sorted({c for c in caps if isinstance(c, str) and valid(c)})[:limit]


def is_granted(cap: str, granted: Iterable[str]) -> bool:
    g = set(granted)
    return cap in g or cap in IMPLICIT or (repo_slug(cap) is not None and REPO_ANY in g)


def effective(reported: Iterable[str], granted: Iterable[str]) -> list[str]:
    g = set(granted)
    return sorted(c for c in set(reported) if valid(c) and is_granted(c, g))


def label_tr(cap: str) -> str:
    if (slug := repo_slug(cap)) is not None:
        return f"{slug} deposu"
    return {REPO_ANY: "proje depoları", CLAUDE: "Claude CLI", CHROME_GSC: "Chrome (Search Console / Play Console)",
            UITEST: "UI testi (tarayıcı)", LEGACY_GSC: "eski GSC verisi",
            OLLAMA: "yerel yapay zekâ (Ollama)"}.get(cap, cap)
