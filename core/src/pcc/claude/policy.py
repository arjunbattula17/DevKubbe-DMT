# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Claude güvenlik politikası — saf fonksiyonlar, veritabanına/ağa bağımlı değildir.

Plan §8.10 / CLAUDE.md §28-29'daki 8 katmandan kodla uygulanabilir olanları burada modeller:
1. Yetenek kaldırma (stripped_environment)
2. Ayar izolasyonu (isolated_settings_args) — gerçek CLI çağrısı bu fazda yok, sadece argüman listesi
3. PreToolUse koruması: is_command_allowed, is_path_allowed (fail-closed: hata/bilinmeyen -> reddet)
5. Diff kapsam denetimi: scan_diff
Her fonksiyon PolicyDecision döner: allowed=False ise reason_tr açıklar.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

POLICY_VERSION = "1.0.0-yerel"  # gerçek yürütme açılınca ayrı bir sürüme geçilir (self-test tetikler)

# Ortama ASLA kopyalanmayacak ortam değişkeni adları / dosya adları (yetenek kaldırma).
STRIPPED_ENV_VARS: frozenset[str] = frozenset({
    "GIT_ASKPASS", "GITHUB_TOKEN", "GH_TOKEN", "SSH_AUTH_SOCK", "SSH_AGENT_PID",
    "DATABASE_URL", "PCC_SECRET_KEY", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY",
})
STRIPPED_FILE_NAMES: frozenset[str] = frozenset({".env", ".env.local", ".env.production", "id_rsa", "id_ed25519"})

# Komut zincirlerini ayırmak için kullanılan kabuk operatörleri.
_CHAIN_SPLIT_RE = re.compile(r"&&|\|\||[|;]|\n")

# Yasak komut desenleri (plan §8.10 madde 3): DB silme/sıfırlama, migrate reset, git push/reset --hard/filter,
# docker/ssh/coolify, DNS. Madde madde ayrı regex: tek bir parça yakalarsa komut tamamen reddedilir.
FORBIDDEN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("db_sil", re.compile(r"\b(drop\s+database|drop\s+table|truncate\s+table)\b", re.I)),
    ("migrate_reset", re.compile(r"\b(migrate|migration|prisma|alembic|django)\b.*\b(reset|downgrade\s+base)\b",
                                 re.I)),
    ("git_push", re.compile(r"\bgit\s+push\b", re.I)),
    ("git_reset_hard", re.compile(r"\bgit\s+reset\s+--hard\b", re.I)),
    ("git_filter", re.compile(r"\bgit\s+filter-(branch|repo)\b", re.I)),
    ("docker", re.compile(r"\bdocker\b", re.I)),
    ("ssh", re.compile(r"\b(ssh|scp|sftp)\b", re.I)),
    ("coolify", re.compile(r"\bcoolify\b", re.I)),
    ("dns", re.compile(r"\b(nslookup|dig|certbot|route53|cloudflare)\b.*\b(zone|record|dns)\b", re.I)),
    ("rm_rf", re.compile(r"\brm\s+-rf\s+/(?!\s*$)", re.I)),
)

# Güvenli kabul edilen, onay kuyruğuna düşmeyen komutlar (salt-okunur / yerel araçlar).
SAFE_COMMAND_PREFIXES: tuple[str, ...] = (
    "git status", "git diff", "git log", "git show", "git branch --show-current",
    "ruff check", "pytest", "uv run pytest", "uv run ruff", "npm test", "pnpm test",
    "tsc --noEmit", "eslint", "ls", "dir", "cat", "type",
)


@dataclass(frozen=True, slots=True)
class PolicyDecision:
    allowed: bool
    reason_tr: str
    rule: str | None = None


def is_command_allowed(command: str) -> PolicyDecision:
    """Komut zincirini ayrıştırır; her parça yasak listesine karşı denetlenir. Hata/boş -> reddet (fail-closed)."""
    if not command or not command.strip():
        return PolicyDecision(False, "Boş komut reddedildi", rule="bos_komut")
    parts = [p.strip() for p in _CHAIN_SPLIT_RE.split(command) if p.strip()]
    if not parts:
        return PolicyDecision(False, "Ayrıştırılamayan komut reddedildi", rule="ayristirma_hatasi")
    for part in parts:
        for rule, pattern in FORBIDDEN_PATTERNS:
            if pattern.search(part):
                return PolicyDecision(False, f"Yasaklı komut tespit edildi ({rule}): {part}", rule=rule)
    return PolicyDecision(True, "İzinli")


def requires_approval(command: str) -> bool:
    """Yasaklı olmayan ama 'güvenli' listede de olmayan her komut onay kuyruğuna düşer."""
    stripped = command.strip().lower()
    return not any(stripped.startswith(prefix.lower()) for prefix in SAFE_COMMAND_PREFIXES)


def is_path_allowed(path: str, clone_root: Path) -> PolicyDecision:
    """Klon dışına yazma ve gizli dosya okuma/yazmayı reddeder. Hata durumunda reddet."""
    try:
        root = clone_root.resolve()
        target = (clone_root / path).resolve() if not Path(path).is_absolute() else Path(path).resolve()
    except (OSError, ValueError):
        return PolicyDecision(False, "Yol çözümlenemedi", rule="yol_hatasi")
    try:
        target.relative_to(root)
    except ValueError:
        return PolicyDecision(False, f"Klon dışına erişim reddedildi: {path}", rule="klon_disi")
    if target.name in STRIPPED_FILE_NAMES or any(part in STRIPPED_FILE_NAMES for part in target.parts):
        return PolicyDecision(False, f"Gizli/duyarlı dosyaya erişim reddedildi: {path}", rule="gizli_dosya")
    return PolicyDecision(True, "İzinli")


def stripped_environment(env: dict[str, str]) -> dict[str, str]:
    """Ajan ortamına geçirilecek ortam değişkenlerini üretir: duyarlı anahtarlar çıkarılır."""
    return {k: v for k, v in env.items() if k not in STRIPPED_ENV_VARS}


# Diff kapsam denetimi (madde 5): izinli dosya desenleri + en fazla dosya sayısı.
# Kural izni olmadan lockfile/migration/robots/sitemap/redirect dosyaları asla değiştirilemez.
_SENSITIVE_PATTERNS: tuple[re.Pattern[str]] = (
    re.compile(r"(^|/)(package-lock\.json|pnpm-lock\.yaml|uv\.lock|yarn\.lock|composer\.lock)$"),
    re.compile(r"(^|/)migrations?/"),
    re.compile(r"(^|/)robots\.txt$"),
    re.compile(r"(^|/)sitemap[^/]*\.xml$"),
    re.compile(r"(^|/)(redirects?\.(json|js|ts)|_redirects|vercel\.json)$"),
    re.compile(r"(^|/)\.env"),
)


@dataclass(frozen=True, slots=True)
class DiffScanResult:
    allowed: bool
    reason_tr: str
    sensitive_files: tuple[str, ...] = field(default_factory=tuple)
    file_count: int = 0


def scan_diff(changed_files: list[str], *, allowed_glob_patterns: tuple[str, ...], max_files: int = 25,
             allow_sensitive: bool = False) -> DiffScanResult:
    """Değişen dosya listesini kapsam kurallarına karşı denetler. Boş liste de reddedilir (şüpheli/no-op)."""
    if not changed_files:
        return DiffScanResult(False, "Değişen dosya yok; kapsam denetimi anlamsız", file_count=0)
    if len(changed_files) > max_files:
        return DiffScanResult(False, f"Dosya sayısı sınırı aşıldı: {len(changed_files)} > {max_files}",
                              file_count=len(changed_files))
    sensitive = tuple(f for f in changed_files if any(p.search(f.replace("\\", "/")) for p in _SENSITIVE_PATTERNS))
    if sensitive and not allow_sensitive:
        return DiffScanResult(False, "Kural izni olmadan değiştirilemeyecek dosyalar var: " + ", ".join(sensitive),
                              sensitive_files=sensitive, file_count=len(changed_files))
    if allowed_glob_patterns:
        outside = [f for f in changed_files
                  if not any(PurePosixPath(f.replace("\\", "/")).match(pat) for pat in allowed_glob_patterns)]
        if outside:
            return DiffScanResult(False, "İzinli desen dışında dosya: " + ", ".join(outside),
                                  file_count=len(changed_files))
    return DiffScanResult(True, "İzinli", sensitive_files=sensitive, file_count=len(changed_files))


def risk_for_action(kind: str) -> str:
    """Plan §8.10 madde 6: branch push = risk B, main'e merge = risk C (production deploy)."""
    if kind == "main_merge":
        return "C"
    if kind == "branch_push":
        return "B"
    return "A"
