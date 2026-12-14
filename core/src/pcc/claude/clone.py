# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Klon planı: `<veri kökü>/clones/<proje>/` yolu ve `pcc/T-<no>-<ad>` dal adı hesaplanır.

BU FAZDA GERÇEK KLONLAMA YAPILMAZ. Yalnızca plan (yol + dal adı + "henüz klonlanmadı" durumu) üretilir.
Gerçek klonlama ayrı bir açık kullanıcı onayıyla etkinleştirilecek; varsayılan olarak kapalıdır
(bkz. `pcc.claude.policy.POLICY_VERSION` — gerçek yürütme açılınca ayrı bir sürüme geçilir).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from pcc.paths import default_root

REAL_CLONING_ENABLED = False  # kasıtlı olarak sabit kapalı; açılması ayrı kullanıcı onayı + kod değişikliği ister


def clone_root() -> Path:
    """Klonların kökü: veri klasörünün altında (kişiye özel sabit yol yok; `PCC_DATA_DIR` ile değişir)."""
    return default_root() / "clones"


_SLUG_RE = re.compile(r"[^a-z0-9-]+")


def _slugify(text: str) -> str:
    s = _SLUG_RE.sub("-", text.lower()).strip("-")
    return s or "gorev"


def branch_name(task_id: int, title_tr: str) -> str:
    return f"pcc/T-{task_id}-{_slugify(title_tr)[:40]}"


def clone_plan(project_slug: str, task_id: int, title_tr: str) -> dict[str, Any]:
    """Gerçek klonlama yapmadan, nerede/hangi dalda çalışılacağını planlar."""
    path = clone_root() / project_slug
    return {
        "clone_path": str(path),
        "branch_name": branch_name(task_id, title_tr),
        "real_cloning_enabled": REAL_CLONING_ENABLED,
        "status_tr": "Henüz klonlanmadı (gerçek klonlama bu sürümde kapalı; kullanıcı onayı gerekir)",
    }


def is_within_clone(path: str | Path, clone_root: str | Path) -> bool:
    """Bir yolun klon kökü içinde olup olmadığını güvenli şekilde denetler (sembolik bağlantı/`..` dahil)."""
    try:
        root = Path(clone_root).resolve()
        target = Path(path).resolve()
        target.relative_to(root)
        return True
    except (OSError, ValueError):
        return False
