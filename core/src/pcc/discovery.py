# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Proje keşfi: yerel git repoları + eski GSC mülkleri → proje önerileri.

Tamamen SALT-OKUNUR çalışır:
- git komutları GIT_OPTIONAL_LOCKS=0 ile çalışır (git status bile indeks/kilit yazmaz), ağ kullanılmaz
  (fetch yok; ileri/geri sayıları yerel uzak-izleme referanslarından hesaplanır).
- Repo dosyaları yalnızca okunur; alan adı ipuçları kaynak/yapılandırma dosyalarından sayılır.
Öneriler kullanıcı onayı olmadan projeye dönüşmez.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pcc.legacy_gsc import LegacyError, property_domain
from pcc.projects import ProjectError, slugify
from pcc.search import fold

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext
    from pcc.services import Services

_SKIP_DIRS = {
    "node_modules", ".git", ".next", "dist", "build", "out", "vendor", "public", ".venv", "venv", "coverage",
    ".turbo", "android", "ios", ".cache", "target", "__pycache__", ".kilo", ".claude", ".vercel", ".idea",
    ".vscode", "storage", "uploads", "tmp", "logs",
}
_EXTS = {".ts", ".tsx", ".js", ".mjs", ".cjs", ".json", ".md", ".html", ".htm", ".php", ".py", ".toml",
         ".yml", ".yaml", ".txt", ".xml", ".example"}
_SKIP_FILES = {"package-lock.json", "pnpm-lock.yaml", "yarn.lock", "composer.lock", "uv.lock"}
_URL = re.compile(r"https?://([a-z0-9][a-z0-9.-]*\.[a-z]{2,63})", re.IGNORECASE)
_THIRD_PARTY = (
    "github.com", "githubusercontent.com", "googleapis.com", "google.com", "gstatic.com", "schema.org", "w3.org",
    "facebook.com", "instagram.com", "twitter.com", "x.com", "youtube.com", "linkedin.com", "tiktok.com",
    "unsplash.com", "cloudflare.com", "vercel.com", "vercel.app", "npmjs.com", "npmjs.org", "nextjs.org",
    "react.dev", "reactjs.org", "tailwindcss.com", "mozilla.org", "wikipedia.org", "openstreetmap.org",
    "whatsapp.com", "wa.me", "apple.com", "microsoft.com", "anthropic.com", "openai.com", "example.com",
    "localhost", "sentry.io", "firebaseio.com", "firebaseapp.com", "gravatar.com", "pexels.com", "pinterest.com",
    "googletagmanager.com", "google-analytics.com", "doubleclick.net", "jsdelivr.net", "unpkg.com", "cdnjs.com",
    "maps.google.com", "goo.gl", "bit.ly", "t.me", "telegram.org", "semrush.com", "pypi.org", "python.org",
    "prisma.io", "nodejs.org", "docker.com", "coolify.io", "letsencrypt.org", "aladhan.com", "diyanet.gov.tr",
)
_MAX_FILES = 3000
_MAX_BYTES = 256 * 1024


def run_git(path: Path, *args: str, timeout: float = 20) -> str | None:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0", "GCM_INTERACTIVE": "never"}
    try:
        out = subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "-C", str(path), *args],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout, env=env, check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0:
        return None
    return out.stdout.decode("utf-8", errors="replace").strip()


def find_repos(roots: list[str]) -> list[Path]:
    found: list[Path] = []
    for root in roots:
        base = Path(root)
        if not base.is_dir():
            continue
        if (base / ".git").exists():
            found.append(base)
        for child in sorted(base.iterdir(), key=lambda p: p.name.lower()):
            if child.is_dir() and not child.name.startswith(".") and (child / ".git").exists():
                found.append(child)
    return found


def _is_third_party(host: str) -> bool:
    return any(host == t or host.endswith("." + t) for t in _THIRD_PARTY)


def domain_hints(repo: Path) -> Counter:
    hosts: Counter = Counter()
    scanned = 0
    for dirpath, dirnames, filenames in os.walk(repo):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS and not d.startswith(".")]
        for name in filenames:
            if scanned >= _MAX_FILES:
                return hosts
            p = Path(dirpath) / name
            if name in _SKIP_FILES or (p.suffix.lower() not in _EXTS and name not in ("robots.txt", "llms.txt")):
                continue
            try:
                if p.stat().st_size > _MAX_BYTES:
                    continue
                text = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            scanned += 1
            for m in _URL.finditer(text):
                host = m.group(1).lower().rstrip(".")
                if not _is_third_party(host):
                    hosts[host] += 1
    return hosts


def _stack(repo: Path) -> str | None:
    candidates = [
        repo / "package.json", *sorted(repo.glob("*/package.json")), *sorted(repo.glob("apps/*/package.json")),
    ]
    for pj in candidates:
        try:
            data = json.loads(pj.read_text(encoding="utf-8", errors="ignore"))
        except (OSError, ValueError):
            continue
        deps = {**data.get("dependencies", {}), **data.get("devDependencies", {})}
        if "next" in deps:
            return f"Next.js {str(deps['next']).lstrip('^~')}"
        if "@nestjs/core" in deps:
            return "NestJS"
        if "vite" in deps:
            return "Vite"
        if "express" in deps:
            return "Express"
    if (repo / "composer.json").is_file():
        return "PHP (Composer)"
    if (repo / "pyproject.toml").is_file() or (repo / "requirements.txt").is_file():
        return "Python"
    if any(repo.glob("*.html")):
        return "Statik HTML"
    return None


def _content_hints(repo: Path) -> dict[str, int]:
    hints = {
        "blog_md": len(list(repo.glob("*/blogs/*.md"))) + len(list(repo.glob("blogs/*.md"))),
        "blog_content_md": len(list(repo.glob("apps/*/src/data/blog-content/*.md"))),
        "content_articles_md": len(list(repo.glob("content/articles/*.md"))),
        "blog_html": len(list(repo.glob("blog/*.html"))),
    }
    return {k: v for k, v in hints.items() if v}


def inspect_repo(path: Path) -> dict[str, Any]:
    git_entry = path / ".git"
    remotes: dict[str, str] = {}
    for line in (run_git(path, "remote", "-v") or "").splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[2] == "(fetch)":
            remotes[parts[0]] = parts[1]
    remote_name = "origin" if "origin" in remotes else (next(iter(remotes)) if remotes else None)
    # Henüz commit'i olmayan depoda HEAD çözülemez; dal adı sembolik başvurudan okunur.
    branch = run_git(path, "rev-parse", "--abbrev-ref", "HEAD") or run_git(path, "symbolic-ref", "--short", "HEAD")
    default_branch = None
    if remote_name:
        ref = run_git(path, "symbolic-ref", "--short", f"refs/remotes/{remote_name}/HEAD")
        if ref and "/" in ref:
            default_branch = ref.split("/", 1)[1]
        if not default_branch:
            remote_branches = run_git(path, "branch", "-r", "--format=%(refname:short)") or ""
            for cand in ("main", "master"):
                if f"{remote_name}/{cand}" in remote_branches.split():
                    default_branch = cand
                    break
    status = run_git(path, "status", "--porcelain=v1", timeout=40)
    ahead = behind = None
    counts = run_git(path, "rev-list", "--left-right", "--count", "HEAD...@{u}")
    if counts and len(counts.split()) == 2:
        ahead, behind = (int(x) for x in counts.split())
    hosts = domain_hints(path)
    return {
        "path": str(path),
        "folder": path.name,
        "is_worktree": git_entry.is_file(),
        "remotes": remotes,
        "remote_name": remote_name,
        "remote_url": remotes.get(remote_name) if remote_name else None,
        "branch": branch,
        "default_branch": default_branch or branch,
        "dirty": len(status.splitlines()) if status else 0,
        "ahead": ahead,
        "behind": behind,
        "last_commit_at": run_git(path, "log", "-1", "--format=%cI"),
        "stack": _stack(path),
        "content_hints": _content_hints(path),
        "top_hosts": hosts.most_common(8),
        "_hosts": hosts,
    }


def _score(repo: dict[str, Any], domain: str) -> int:
    hosts: Counter = repo["_hosts"]
    score = sum(n for h, n in hosts.items() if h == domain or h.endswith("." + domain))
    if repo["is_worktree"]:
        score //= 10  # worktree kopyaları asıl repodan önce seçilmesin
    return score


def _folder_matches(repo: dict[str, Any], domain: str) -> bool:
    label = re.sub(r"[^a-z0-9]", "", domain.split(".")[0])
    folder = re.sub(r"[^a-z0-9]", "", fold(repo["folder"]))
    return len(label) >= 4 and label in folder


def _assign(repos: list[dict[str, Any]], domains: dict[str, str]) -> dict[str, tuple[dict[str, Any], int]]:
    """Mülk ↔ repo bire bir eşleştirmesi.

    Bir repoda başka bir sitenin alan adı (ör. ortak/partner bağlantıları) çok geçebilir; bu yüzden ham
    sayı tek başına yetmez. Bir çift ancak (a) o alan adı repodaki GSC alan adları arasında baskınsa
    (en yüksek sayının en az yarısı) ya da (b) klasör adı alan adıyla örtüşüyorsa adaydır.
    Sıralama: klasör eşleşmesi → baskınlık → sayı; açgözlü bire bir atama.
    """
    pairs = []
    for r in repos:
        scores = {prop: _score(r, d) for prop, d in domains.items()}
        top = max(scores.values(), default=0)
        for prop, s in scores.items():
            if s < 3:
                continue
            rel = s / top if top else 0.0
            folder = _folder_matches(r, domains[prop])
            if rel >= 0.5 or folder:
                pairs.append((folder, rel, s, prop, r))
    pairs.sort(key=lambda p: (p[0], p[1], p[2]), reverse=True)
    assigned: dict[str, tuple[dict[str, Any], int]] = {}
    taken: set[str] = set()
    for _folder, _rel, s, prop, r in pairs:
        if prop in assigned or r["path"] in taken:
            continue
        assigned[prop] = (r, s)
        taken.add(r["path"])
    return assigned


def _primary_host(domain: str, prop: str, repo: dict[str, Any] | None) -> str:
    if not prop.startswith("sc-domain:"):
        return property_domain(prop)
    if repo:
        hosts: Counter = repo["_hosts"]
        apex, www = hosts.get(domain, 0), hosts.get("www." + domain, 0)
        if www > apex:
            return "www." + domain
    return domain


def build_suggestions(svc: Services, ctx: JobContext | None = None) -> dict[str, Any]:
    roots = list(svc.settings.get("discovery.roots"))
    repo_paths = find_repos(roots)
    repos: list[dict[str, Any]] = []
    for i, p in enumerate(repo_paths):
        if ctx:
            ctx.check_cancel()
            ctx.progress(i / max(1, len(repo_paths)) * 0.9, f"Repo inceleniyor: {p.name}")
        repos.append(inspect_repo(p))

    try:
        properties = svc.legacy.properties()
        gsc_note = None
    except LegacyError as exc:
        properties, gsc_note = [], str(exc)

    existing_slugs = {r["slug"] for r in svc.db.query("SELECT slug FROM projects")}
    existing_hosts = {r["host"] for r in svc.db.query("SELECT host FROM project_hosts")}
    domains = {p["site"]: property_domain(p["site"]).removeprefix("www.") for p in properties}
    assignment = _assign(repos, domains)
    used_repos: set[str] = set()
    suggestions: list[dict[str, Any]] = []

    for prop in properties:
        domain = domains[prop["site"]]
        repo, score = assignment.get(prop["site"], (None, 0))
        primary = _primary_host(domain, prop["site"], repo)
        label = domain.split(".")[0]
        slug = slugify(label)
        notes: list[str] = []
        if repo:
            used_repos.add(repo["path"])
            if repo["dirty"]:
                notes.append(f"Repoda commit edilmemiş {repo['dirty']} değişiklik var (DevKubbe bu kopyaya dokunmaz).")
            if repo["behind"]:
                notes.append(f"Yerel kopya uzak daldan {repo['behind']} commit geride.")
        else:
            notes.append("Yerel repo bulunamadı: yalnızca dışarıdan tarama ve GSC (Claude ile işlem yapılamaz).")
        exists = slug in existing_slugs or primary in existing_hosts
        suggestions.append({
            "key": f"gsc:{prop['site']}",
            "selected": not exists,
            "exists": exists,
            "name": label[:1].upper() + label[1:],
            "slug": slug,
            "primary_domain": primary,
            "gsc_property": prop["site"],
            "repo": _public_repo(repo) if repo else None,
            "confidence": "yuksek" if score >= 20 else ("orta" if repo else "dusuk"),
            "match_score": score,
            "notes_tr": notes,
        })

    unmatched = [_public_repo(r) for r in repos if r["path"] not in used_repos]
    return {"roots": roots, "gsc_note": gsc_note, "suggestions": suggestions, "unmatched_repos": unmatched,
            "repo_count": len(repos)}


def _public_repo(r: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in r.items() if not k.startswith("_")}


def apply_suggestions(svc: Services, items: list[dict[str, Any]]) -> dict[str, Any]:
    created, skipped = [], []
    for it in items:
        connections = []
        if it.get("gsc_property"):
            connections.append({"kind": "gsc", "config": {"property": it["gsc_property"]}})
        repo = it.get("repo") or None
        if repo and repo.get("path"):
            connections.append({"kind": "repo", "config": {
                "path": repo["path"], "remote_name": repo.get("remote_name"),
                "remote_url": repo.get("remote_url"), "default_branch": repo.get("default_branch"),
            }})
        try:
            p = svc.projects.create({
                "name": it["name"], "slug": it.get("slug"), "primary_domain": it.get("primary_domain"),
                "server_ref": it.get("server_ref"), "connections": connections, "tags": it.get("tags") or [],
            }, actor="kesif-sihirbazi")
            created.append({"id": p["id"], "slug": p["slug"], "name": p["name"]})
        except (ProjectError, KeyError) as exc:
            skipped.append({"name": it.get("name"), "reason": str(exc)})
    svc.audit.record("discovery.apply", f"Keşif sihirbazı: {len(created)} proje oluşturuldu",
                     actor_type="user", actor="kullanici", details={"olusturulan": created, "atlanan": skipped})
    return {"created": created, "skipped": skipped}


def discovery_job(ctx: JobContext) -> dict[str, Any]:
    result = build_suggestions(ctx.svc, ctx)
    ctx.progress(1.0, "Keşif tamamlandı", force=True)
    return result
