# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Repo bağımlılık zafiyeti ve gizli anahtar taraması.

BU SÜRÜMDE GERÇEK TARAMA YAPILMAZ: gerçek proje klonu Faz 14'te kasıtlı olarak kapalı
(bkz. pcc.claude.clone.REAL_CLONING_ENABLED). Bu modül klon yolunu (`clone_plan`) hesaplar, yol
diskte yoksa (her zaman böyle, gerçek klonlama açılana kadar) "kontrol edilmedi" döner — PCC bu
fazda kullanıcının gerçek repo dosyalarını ASLA okumaz.

Yol gerçekten var olsaydı (ileride REAL_CLONING_ENABLED=True olduğunda) bu fonksiyonlar dosyaları
yalnızca okur (salt-okunur), eşleşen gizli değerleri hiçbir koşulda ham olarak saklamaz — yalnızca
maskelenmiş önizleme + sha256 hash tutulur.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pcc.secaudit.model import SECRET_PATTERNS, mask

REAL_DEPENDENCY_AUDIT_ENABLED = False  # kasıtlı olarak sabit kapalı; npm/pnpm audit dış registry'ye istek atar
MAX_SCAN_FILES = 5000
SKIP_DIRS = {".git", "node_modules", ".next", "dist", "build", "venv", ".venv"}


@dataclass(frozen=True, slots=True)
class SecretFinding:
    file_path: str
    line_no: int
    pattern_kind: str
    masked: str
    value_hash: str


class RepoAuditError(RuntimeError):
    pass


def scan_secrets(repo_root: Path) -> list[SecretFinding]:
    """Yalnızca `repo_root` diskte gerçekten varsa çalışır; dosya içerikleri okunur ama asla saklanmaz,
    her eşleşme için anında maskelenip hash'lenir."""
    if not repo_root.is_dir():
        raise RepoAuditError(f"Repo yolu diskte yok: {repo_root}")
    findings: list[SecretFinding] = []
    checked = 0
    for path in repo_root.rglob("*"):
        if checked >= MAX_SCAN_FILES:
            break
        if not path.is_file() or any(part in SKIP_DIRS for part in path.parts):
            continue
        checked += 1
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for line_no, line in enumerate(text.splitlines(), start=1):
            for kind, pattern in SECRET_PATTERNS:
                m = pattern.search(line)
                if not m:
                    continue
                value = m.group(0)
                findings.append(SecretFinding(
                    str(path.relative_to(repo_root)), line_no, kind, mask(value),
                    hashlib.sha256(value.encode("utf-8")).hexdigest(),
                ))
    return findings


def audit_dependencies(repo_root: Path, ecosystem: str = "npm") -> dict[str, Any]:
    """REAL_DEPENDENCY_AUDIT_ENABLED=False olduğu için her zaman 'kontrol edilmedi' döner (dış registry
    çağrısı yapılmaz). İleride açılırsa `npm audit --json` / `pnpm audit --json` yerelde çalıştırılıp
    yalnızca zafiyet sayıları ayrıştırılır; paket adı/sürüm dışında veri saklanmaz."""
    if not REAL_DEPENDENCY_AUDIT_ENABLED:
        return {"ecosystem": ecosystem, "checked": False,
                "reason_tr": "Gerçek bağımlılık taraması bu sürümde kapalı"}
    if not repo_root.is_dir():
        return {"ecosystem": ecosystem, "checked": False, "reason_tr": f"Repo yolu diskte yok: {repo_root}"}
    tool = "pnpm" if (repo_root / "pnpm-lock.yaml").exists() else "npm"
    if not shutil.which(tool):
        return {"ecosystem": ecosystem, "checked": False, "reason_tr": f"'{tool}' bulunamadı"}
    try:
        out = subprocess.run([tool, "audit", "--json"], cwd=repo_root, capture_output=True, text=True, timeout=120,
                             stdin=subprocess.DEVNULL)
        data = json.loads(out.stdout or "{}")
    except Exception as exc:
        return {"ecosystem": ecosystem, "checked": False, "reason_tr": f"Tarama başarısız: {type(exc).__name__}"}
    sev = data.get("metadata", {}).get("vulnerabilities", {})
    return {"ecosystem": ecosystem, "checked": True, "low": sev.get("low", 0), "moderate": sev.get("moderate", 0),
            "high": sev.get("high", 0), "critical": sev.get("critical", 0)}
