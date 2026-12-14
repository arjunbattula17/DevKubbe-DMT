# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""GitHub salt-okunur erişim (Faz 43): git izlemenin belirteci ve push yapan hesabın okunması.

- Belirteç `pcc.credentials`'ta `github.read` etiketiyle saklanır (fine-grained, yalnız "Contents: read" ve
  "Metadata: read"). API belirteci geri döndürmez; loglarda görünmez (`register_secret`).
- git'e belirteç komut satırıyla değil ortam değişkeniyle (`GIT_CONFIG_*` → `http.<github>.extraheader`) verilir:
  süreç listesinde görünmez. Yalnız `https://github.com/` adreslerine gider.
- Push yapan hesap GitHub'ın "repository activity" API'sinden okunur: GitHub kimliğini doğruladığı için commit
  e-postasından (herkes yazabilir) önceliklidir. API yoksa/okunamazsa eşleme e-postaya düşer, hata sayılmaz.
- Testlerde ağa çıkılmaz: `transport` verilir ya da `push_activity` yamalanır.
"""

from __future__ import annotations

import base64
import re
from typing import TYPE_CHECKING, Any

from pcc import __version__
from pcc.credentials import CredentialError
from pcc.logsetup import register_secret

if TYPE_CHECKING:
    from pcc.services import Services

LABEL = "github.read"
KIND = "github_token"
API = "https://api.github.com"
USER_AGENT = f"PCC/{__version__} (git izleme; salt-okunur)"
_REPO = re.compile(r"^https://github\.com/([A-Za-z0-9._-]+)/([A-Za-z0-9._-]+?)(?:\.git)?/?$")
_TOKEN = re.compile(r"^(github_pat_[A-Za-z0-9_]{20,255}|gh[pousr]_[A-Za-z0-9]{20,255})$")


class GitHubError(RuntimeError):
    pass


def repo_of(remote: str | None) -> tuple[str, str] | None:
    """'https://github.com/a/b.git' → ('a', 'b'); GitHub dışı adres → None."""
    m = _REPO.match((remote or "").strip())
    return (m.group(1), m.group(2)) if m else None


def valid_token(token: str) -> bool:
    return bool(_TOKEN.match(token.strip()))


def token(svc: Services) -> str | None:
    """Kayıtlı belirteç; yoksa ya da bu ortamda çözülemiyorsa None (izleme belirteçsiz denemeye devam eder)."""
    if svc.db.one("SELECT 1 FROM credentials WHERE label=?", (LABEL,)) is None:
        return None
    try:
        return svc.credentials.get_secret(LABEL)
    except CredentialError:
        return None


def git_env(tok: str | None) -> dict[str, str]:
    """git için ortam: belirteç yalnız github.com isteklerine Authorization başlığı olarak eklenir."""
    if not tok:
        return {}
    basic = base64.b64encode(f"x-access-token:{tok}".encode()).decode("ascii")
    register_secret(basic)
    return {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "http.https://github.com/.extraheader",
            "GIT_CONFIG_VALUE_0": f"AUTHORIZATION: basic {basic}"}


def _client(tok: str, transport: Any = None) -> Any:
    import httpx2

    return httpx2.Client(base_url=API, transport=transport, timeout=httpx2.Timeout(15.0, connect=8.0),
                         follow_redirects=False,
                         headers={"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json",
                                  "X-GitHub-Api-Version": "2022-11-28", "User-Agent": USER_AGENT})


def _get(tok: str, path: str, params: dict[str, Any] | None = None, transport: Any = None) -> Any:
    try:
        with _client(tok, transport) as http:
            r = http.get(path, params=params)
    except Exception as exc:
        raise GitHubError(f"GitHub'a ulaşılamadı ({type(exc).__name__})") from exc
    if r.status_code == 401:
        raise GitHubError("GitHub belirteci geçersiz ya da süresi dolmuş (401)")
    if r.status_code in (403, 404):
        raise GitHubError(f"GitHub belirtecinin bu depoya okuma izni yok ya da depo bulunamadı ({r.status_code})")
    if r.status_code >= 400:
        raise GitHubError(f"GitHub hata döndürdü: HTTP {r.status_code}")
    try:
        return r.json()
    except ValueError as exc:
        raise GitHubError("GitHub yanıtı okunamadı") from exc


def check_token(tok: str, transport: Any = None) -> dict[str, Any]:
    """Belirteci doğrular (GET /rate_limit; depo verisi okumaz). Dönen: kalan istek hakkı."""
    data = _get(tok, "/rate_limit", transport=transport)
    core = (data.get("resources") or {}).get("core") or {}
    return {"limit": core.get("limit"), "remaining": core.get("remaining")}


def push_activity(tok: str, owner: str, repo: str, branch: str, transport: Any = None) -> list[dict[str, Any]]:
    """Dala yapılan son push'lar: [{before, after, login, at}] (yeniden eskiye). Zorla push da listelenir."""
    data = _get(tok, f"/repos/{owner}/{repo}/activity",
                {"ref": f"refs/heads/{branch}", "per_page": 30, "direction": "desc"}, transport)
    out = []
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict) or item.get("activity_type") not in ("push", "force_push", "merge_queue_merge"):
            continue
        actor = item.get("actor") if isinstance(item.get("actor"), dict) else {}
        before, after = str(item.get("before") or ""), str(item.get("after") or "")
        if re.fullmatch(r"[0-9a-f]{40}", after):
            out.append({"before": before if re.fullmatch(r"[0-9a-f]{40}", before) else None, "after": after,
                        "login": str(actor.get("login") or "") or None, "at": item.get("timestamp"),
                        "kind": item.get("activity_type")})
    return out
