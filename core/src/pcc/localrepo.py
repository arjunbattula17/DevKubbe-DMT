# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Yerel git deposu: proje.local_repo_path, kullanıcının elle ayarladığı GERÇEK çalışma kopyasıdır
(crawl/gitwatch.py'deki PCC'ye ait salt-okunur bare-mirror'dan ayrı).

Yazma eylemleri yalnız kullanıcının açıkça tetiklediği pull ve commit + push'tur; zamanlanmış
tetikleyici yoktur, her çağrı AuditLog'a yazılır, asla force push yapılmaz. Pull çakışırsa geri alınır.
"""

from __future__ import annotations

import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pcc.agents import caps
from pcc.agents.hub import AgentCallError, AgentUnavailable, user_id_of
from pcc.context import actor_name, current_user
from pcc.coolify import normalize_repo
from pcc.projects import ProjectError
from pcc.team import access

if TYPE_CHECKING:
    from pcc.services import Services

DEFAULT_MESSAGE = "DevKubbe: otomatik commit"
# `git status --branch` başlığı: henüz commit'i olmayan depoda dal adı cümlenin sonunda gelir (ikincisi eski git).
NO_COMMIT_HEADS = ("No commits yet on ", "Initial commit on ")


def _env() -> dict[str, str]:
    return {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}


def _git(path: Path, args: list[str], *, timeout: int = 60) -> tuple[int, str, str]:
    try:
        # stdin miras alınmaz: çekirdeğin stdin'i kabuk kontrol kanalıdır (bkz. crawl/gitwatch.git).
        out = subprocess.run(["git", "-C", str(path), *args], stdin=subprocess.DEVNULL,
                             capture_output=True, timeout=timeout, env=_env(), check=False,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, "", f"{type(exc).__name__}"
    return (out.returncode, out.stdout.decode("utf-8", errors="replace").strip(),
            out.stderr.decode("utf-8", errors="replace").strip())


def _short(err: str) -> str:
    """git'in 'hint:' satırlarını atar, okunur kısa hata bırakır."""
    low = err.lower()
    if "fetch first" in low or "non-fast-forward" in low:
        return "Uzak depoda sizde olmayan commit'ler var (önce pull gerekli)"
    if "could not read username" in low or "authentication" in low or "403" in low:
        return "GitHub kimlik doğrulaması başarısız (bu bilgisayarda depo için yetki yok)"
    if "could not resolve host" in low or "unable to access" in low:
        return "Uzak depoya ulaşılamadı (ağ)"
    text = " ".join(ln for ln in err.splitlines() if ln.strip() and not ln.startswith("hint:"))
    return re.sub(r"([a-zA-Z][a-zA-Z0-9+.-]*://)[^/@\s]*@", r"\1", text)[:300]


# Otomatik commit asla gizli dosya göndermez (2026-11: App Store .p8 anahtarı `git add -A` ile GitHub'a gitti).
SECRET_NAME_PATTERNS = (
    "*.p8", "*.pem", "*.key", "*.p12", "*.pfx", "*.jks", "*.keystore", "authkey_*", "id_rsa*", "id_ed25519*",
    "id_ecdsa*", ".env", ".env.*", "*.env", "credentials.json", "client_secret*.json", "service-account*.json",
    "*.db", "*.sqlite", "*.sqlite3", ".npmrc", ".pypirc", ".netrc", "_netrc",
)
_ENV_SAMPLES = (".env.example", ".env.sample", ".env.ornek", ".env.template")
# Yalnız gerçek anahtar bloğu: başlıktan sonra anahtar gövdesi (≥40 base64 karakter) ya da kapanış satırı gelir.
# Başlığın düz metinde anılması (ör. takvim notunda "'-----BEGIN PRIVATE KEY-----' satırı girilmiş") gizli sayılmaz:
# 2026-11-15'ten beri bir sitenin takvim.json'u bu yüzden engellendi, depo hiç push edilemedi.
_SECRET_CONTENT = re.compile(
    rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----(?:(?:\\[rn]|\s)*[A-Za-z0-9+/=]{40}"
    rb"|(?:\\[rn]|[\sA-Za-z0-9+/=:,-])*?-----END [A-Z0-9 ]*PRIVATE KEY-----)")
_CONTENT_SCAN_MAX = 1024 * 1024


def secret_like(rel: str) -> bool:
    """Ad gizli dosyaya benziyor mu (dosya adı, büyük/küçük harf duyarsız)."""
    from fnmatch import fnmatch

    name = rel.replace("\\", "/").rsplit("/", 1)[-1].lower()
    if name in _ENV_SAMPLES:
        return False
    return any(fnmatch(name, pat) for pat in SECRET_NAME_PATTERNS)


def staged_secrets(path: Path) -> list[str]:
    """Hazırlanmış (staged) değişikliklerde gizli olabilecek dosyalar: ada göre ya da özel anahtar içeriğine göre.
    Silinen dosya sayılmaz (gizli dosyayı depodan çıkarmak engellenmemeli)."""
    code, out, _ = _git(path, ["diff", "--cached", "--name-status", "--no-renames", "-z"])
    if code != 0:
        return []
    parts = out.split("\0")
    found: list[str] = []
    for i in range(0, len(parts) - 1, 2):
        status, rel = parts[i].strip(), parts[i + 1]
        if not rel or status.startswith("D"):
            continue
        if secret_like(rel):
            found.append(rel)
            continue
        f = path / rel
        try:
            if f.is_file() and f.stat().st_size <= _CONTENT_SCAN_MAX and _SECRET_CONTENT.search(f.read_bytes()):
                found.append(rel)
        except OSError:
            continue
    return found


class LocalRepo:
    def __init__(self, svc: Services) -> None:
        self.svc = svc

    _SELECT = (
        "SELECT p.id, p.slug, p.name, coalesce(nullif(p.local_repo_path, ''),"
        " (SELECT json_extract(c.config_json, '$.path') FROM project_connections c"
        "  WHERE c.project_id=p.id AND c.kind='repo' ORDER BY c.id LIMIT 1)) AS local_repo_path"
        " FROM projects p")
    _VISIBLE = " WHERE p.status != 'archived' AND p.release_hidden=0 ORDER BY p.name COLLATE TR"

    def _projects(self) -> list[dict[str, Any]]:
        rows = self.svc.db.query(self._SELECT + self._VISIBLE)
        return [r for r in rows if r["local_repo_path"]]

    def unconfigured(self) -> list[dict[str, Any]]:
        rows = self.svc.db.query(self._SELECT + self._VISIBLE)
        return [{"project_id": r["id"], "name": r["name"]} for r in rows if not r["local_repo_path"]]

    def hidden(self) -> list[dict[str, Any]]:
        rows = self.svc.db.query("SELECT id, name FROM projects WHERE status != 'archived' AND release_hidden=1"
                                 " ORDER BY name COLLATE TR")
        allowed = access.visible_projects(self.svc.db)
        return [{"project_id": r["id"], "name": r["name"]} for r in rows if allowed is None or r["id"] in allowed]

    def overview(self, *, fetch: bool = False) -> dict[str, Any]:
        """Yayın Merkezi listesi. Sunucu kipinde (Faz 44) depolar isteği yapan kişinin bilgisayarındadır: durum
        o kişinin çevrimiçi ajanından okunur; ajanı olmayan ya da klasörü tanıtılmamış proje "tanımsız"dır."""
        if self.svc.cfg.server:
            return self._overview_agents(fetch=fetch)
        return {"repos": self.pending(fetch=fetch), "unconfigured": self.unconfigured(), "hidden": self.hidden(),
                "mode": "local"}

    def set_hidden(self, project_id: int, hidden: bool, *, actor: str = "kullanici") -> dict[str, Any]:
        """Projeyi yalnız Yayın Merkezi listesinden çıkarır / geri ekler; proje ve verisi silinmez."""
        p = self.svc.db.one("SELECT id, name FROM projects WHERE id=?", (project_id,))
        if not p or not access.can_see(self.svc.db, project_id):
            raise ProjectError("Proje bulunamadı")
        with self.svc.db.tx() as c:
            c.execute("UPDATE projects SET release_hidden=? WHERE id=?", (int(hidden), project_id))
        self.svc.audit.record("localrepo.visibility",
                              f"{p['name']}: Commit & Push & Deploy listesinden"
                              f" {'çıkarıldı' if hidden else 'geri eklendi'}",
                              actor_type="user", actor=actor, entity_type="project", entity_id=project_id,
                              project_id=project_id, risk="A", details={"gizli": hidden})
        return {"ok": True, "project_id": project_id, "hidden": hidden}

    def add_folder(self, path: str, *, project_id: int | None = None, name: str | None = None,
                   actor: str = "kullanici") -> dict[str, Any]:
        """Bilgisayardaki bir git klasörünü listeye ekler: var olan projeye bağlar ya da klasör adıyla yeni
        proje açar. Uzak depo adresi repo bağlantısı olarak kaydedilir (Coolify eşleşmesi için).
        Sunucu kipinde klasör isteği yapan kişinin bilgisayarındadır: yol yalnız o bilgisayarın ajan ayarına
        yazılır (sunucuya kaydedilmez; her bilgisayarın yolu kendine özeldir)."""
        if self.svc.cfg.server:
            return self._add_folder_agent(path, project_id=project_id, name=name, actor=actor)
        folder = Path(path.strip().strip('"'))
        info = inspect_folder(folder)
        if project_id is None:
            conn = _repo_conn(info, path=str(folder))
            project = self.svc.projects.create({"name": (name or folder.name).strip(), "connections": [conn]},
                                               actor=actor)
            project_id = int(project["id"])
        self.svc.projects.update(project_id, {"local_repo_path": str(folder)}, actor=actor)
        with self.svc.db.tx() as c:
            c.execute("UPDATE projects SET release_hidden=0 WHERE id=?", (project_id,))
        self.svc.coolify.kick()
        return {"ok": True, "project_id": project_id}

    def commit_detail(self, project_id: int, sha: str) -> dict[str, Any]:
        """Commit'in tamamı yerel depodan okunur: yazar, tarih, tam mesaj, değişen dosyalar."""
        if not re.fullmatch(r"[0-9a-fA-F]{4,40}", sha):
            raise ProjectError("Geçersiz commit kimliği")
        if self.svc.cfg.server:
            out, _ = self._on_agent(project_id, "repo.commit_detail", {"sha": sha}, "Commit ayrıntısı",
                                    timeout=60)
            return out if "found" in out else {"sha": sha, "found": False, "github_url": None,
                                               "reason": out.get("error")}
        p = self._load(project_id)
        if not p:
            return {"sha": sha, "found": False, "github_url": None,
                    "reason": "Projenin bilgisayardaki klasörü tanımlı değil"}
        return commit_detail_at(Path(p["local_repo_path"]), sha)

    def status(self, p: dict[str, Any]) -> dict[str, Any]:
        path = Path(p["local_repo_path"])
        row: dict[str, Any] = {"project_id": p["id"], "slug": p["slug"], "name": p["name"], "path": str(path),
                               "branch": None, "dirty_count": 0, "dirty_files": [], "ahead": 0, "behind": 0,
                               "upstream": None, "upstream_sha": None, "remote_repo": None, "no_commits": False,
                               "error": None}
        if not (path / ".git").exists():
            row["error"] = "Yol bir git deposu değil"
            row["pending"] = False
            return row
        code, out, err = _git(path, ["status", "--porcelain=v1", "--branch"])
        if code != 0:
            row["error"] = f"git status başarısız: {err[:200]}"
            row["pending"] = False
            return row
        lines = out.splitlines()
        head = lines[0][3:] if lines and lines[0].startswith("## ") else ""
        files = [ln[3:] for ln in lines[1:]]
        for prefix in NO_COMMIT_HEADS:
            if head.startswith(prefix):
                head = head.removeprefix(prefix)
                row["no_commits"] = True
        branch, _, rest = head.partition("...")
        row["branch"] = branch.split(" ")[0] or None
        if rest:
            row["upstream"] = rest.split(" ")[0]
            if "ahead " in rest:
                row["ahead"] = int(rest.split("ahead ")[1].split("]")[0].split(",")[0])
            if "behind " in rest:
                row["behind"] = int(rest.split("behind ")[1].split("]")[0])
        elif not row["no_commits"]:   # yeni `git init` deposu sorun değildir: henüz commit yok
            row["error"] = "Uzak takip dalı (upstream) yok — push edilemez"
        if row["upstream"]:
            code, sha, _ = _git(path, ["rev-parse", "@{u}"])
            row["upstream_sha"] = sha if code == 0 else None
            code, url, _ = _git(path, ["remote", "get-url", row["upstream"].split("/")[0]])
            row["remote_repo"] = normalize_repo(url) if code == 0 else None
        row["dirty_count"] = len(files)
        row["dirty_files"] = files[:50]
        row["pending"] = bool(files or row["ahead"]) and not _is_new(row)
        return row

    def _fetch(self, path: Path) -> str | None:
        code, _, err = _git(path, ["fetch", "--prune"], timeout=90)
        return None if code == 0 else _short(err)

    def pending(self, *, fetch: bool = False) -> list[dict[str, Any]]:
        """fetch=True: önce uzak depolar paralel çekilir (yalnız uzak takip dalları güncellenir,
        çalışma kopyasına dokunulmaz); ardından durum hesaplanır."""
        if self.svc.cfg.server:
            return self._overview_agents(fetch=fetch)["repos"]
        if fetch:
            self.svc.coolify.kick()
        return self.pending_of(self._projects(), fetch=fetch)

    def pending_of(self, projects: list[dict[str, Any]], *, fetch: bool) -> list[dict[str, Any]]:
        fetch_errors: dict[int, str | None] = {}
        if fetch:
            valid = [p for p in projects if (Path(p["local_repo_path"]) / ".git").exists()]
            with ThreadPoolExecutor(max_workers=6) as pool:
                errors = pool.map(lambda p: self._fetch(Path(p["local_repo_path"])), valid)
                fetch_errors = {p["id"]: e for p, e in zip(valid, errors, strict=True)}
        rows = []
        for p in projects:
            row = self.status(p)
            row["fetched"] = p["id"] in fetch_errors and fetch_errors[p["id"]] is None
            # Commit'i ve uzak dalı olmayan depoda çekilecek bir şey yoktur; "uzak depo yok" hatası sorun sayılmaz.
            row["fetch_error"] = None if _is_new(row) else fetch_errors.get(p["id"])
            rows.append(row)
        return rows

    def _load(self, project_id: int) -> dict[str, Any] | None:
        if self.svc.cfg.server:
            return None  # sunucuda çalışma kopyası yok; depolar kişilerin bilgisayarında (ajan)
        p = self.svc.db.one(self._SELECT + " WHERE p.id=?", (project_id,))
        return p if p and p["local_repo_path"] else None

    def repo_path(self, project_id: int) -> Path | None:
        """Projenin bilgisayardaki git deposu (elle ayarlanan yol ya da bağlı repo bağlantısı)."""
        p = self._load(project_id)
        return Path(p["local_repo_path"]) if p else None

    def _pull(self, path: Path) -> str | None:
        """Uzak commit'ler alınır; push edilmemiş yerel commit'ler üstüne yeniden uygulanır (rebase),
        commit edilmemiş dosyalar geçici saklanıp geri konur (autostash). Çakışmada geri alınır."""
        code, out, err = _git(path, ["pull", "--rebase", "--autostash"], timeout=180)
        if code == 0:
            # Saklanan (commit edilmemiş) değişiklikler geri konurken çakışırsa git yine 0 döner; başarı sayılmaz.
            _, unmerged, _ = _git(path, ["diff", "--name-only", "--diff-filter=U"])
            if unmerged:
                files = ", ".join(unmerged.splitlines()[:5])
                return (f"Uzaktaki değişiklikler çekildi ama commit edilmemiş değişiklikleriniz şu dosyalarda çakıştı: "
                        f"{files}. Değişiklikleriniz kaybolmadı (git stash'te duruyor); dosyalar elle düzeltilmeli")
            return None
        _git(path, ["rebase", "--abort"])
        if "conflict" in (out + err).lower():
            return "Çakışma var, otomatik birleştirilemedi — depo eski haline döndürüldü, elle çözülmeli"
        return _short(err or out)

    @staticmethod
    def _overlap(path: Path, dirty_files: list[str]) -> list[str]:
        """Commit edilmemiş dosyalardan uzakta da değişmiş olanlar (çekilirse çakışabilir)."""
        if not dirty_files:
            return []
        code, out, _ = _git(path, ["diff", "--name-only", "HEAD", "@{u}"])
        if code != 0:
            return []
        incoming = set(out.splitlines())
        mine = {f.split(" -> ")[-1].strip().strip('"') for f in dirty_files}
        return sorted(mine & incoming)

    # ==== pull / commit + push: git adımı (yerelde ya da ajanda) + denetim kaydı (her zaman burada) ==========
    def pull(self, project_id: int, *, actor: str = "kullanici") -> dict[str, Any]:
        if self.svc.cfg.server:
            result, p = self._on_agent(project_id, "repo.pull", {}, "pull")
        else:
            p = self._load(project_id)
            if not p:
                return {"project_id": project_id, "ok": False, "pulled": False, "error": "Yerel yol yapılandırılmamış"}
            result = self.pull_at(p)
        result["project_id"] = project_id
        if result.pop("attempted", False):
            err = result.get("error")
            self.svc.audit.record("localrepo.pull", f"{p['name']}: {'pull başarısız' if err else 'pull yapıldı'}",
                                  actor_type="user", actor=actor, entity_type="project", entity_id=project_id,
                                  project_id=project_id, risk="B", result="error" if err else "ok",
                                  details={"dal": result.pop("branch", None), "cekilen": result.get("count"),
                                           "hata": err, "ajan": result.get("agent_name")})
        return result

    def pull_at(self, p: dict[str, Any]) -> dict[str, Any]:
        """Veritabanına dokunmaz (ajanda da çalışır); `attempted`: pull denendi, denetim kaydı yazılmalı."""
        path = Path(p["local_repo_path"])
        result: dict[str, Any] = {"name": p["name"], "pulled": False, "committed": False, "pushed": False}
        if (path / ".git").exists() and (err := self._fetch(path)):
            return {**result, "ok": False, "error": f"fetch başarısız: {err}"}
        st = self.status(p)
        if st["error"]:
            return {**result, "ok": False, "error": st["error"]}
        if not st["behind"]:
            return {**result, "ok": True, "note": "Çekilecek değişiklik yok"}
        if overlap := self._overlap(path, st["dirty_files"]):
            return {**result, "ok": False,
                    "error": f"Çekilmedi — şu dosyalar hem sizde (commit edilmemiş) hem uzakta değişmiş: "
                             f"{', '.join(overlap[:5])}. Önce \"Commit + push\" yapın: çakışırsa her şey "
                             f"otomatik geri alınır ve hiçbir şey kaybolmaz"}
        err = self._pull(path)
        base = {**result, "attempted": True, "branch": st["branch"], "count": st["behind"]}
        if err:
            return {**base, "ok": False, "error": f"pull başarısız: {err}"}
        return {**base, "ok": True, "pulled": True}

    def pull_all(self, *, actor: str = "kullanici") -> list[dict[str, Any]]:
        return [self.pull(r["project_id"], actor=actor)
                for r in self.pending(fetch=True) if r["behind"] and not r["error"]]

    def commit_push(self, project_id: int, *, message: str = DEFAULT_MESSAGE,
                    actor: str = "kullanici") -> dict[str, Any]:
        """Sıra: fetch → (değişen dosya varsa) commit → (uzak öndeyse) pull --rebase → push. Sunucu kipinde
        commit, isteği yapan kişinin bilgisayarında o kişinin git kimliğiyle yapılır."""
        if self.svc.cfg.server:
            result, p = self._on_agent(project_id, "repo.commit_push", {"message": message}, "commit + push",
                                       timeout=600)
        else:
            p = self._load(project_id)
            if not p:
                return {"project_id": project_id, "ok": False, "error": "Yerel yol yapılandırılmamış"}
            result = self.commit_push_at(p, message=message)
        result["project_id"] = project_id
        audit = result.pop("audit", None)
        if audit is None:
            return result
        agent = result.get("agent_name")
        if not result.get("ok"):
            self.svc.audit.record("localrepo.commit_push", f"{p['name']}: {audit['stage']} başarısız",
                                  actor_type="user", actor=actor, entity_type="project", entity_id=project_id,
                                  project_id=project_id, result="error", risk="C",
                                  details={"asama": audit["stage"], "committed": result.get("committed"),
                                           "pulled": result.get("pulled"), "hata": str(audit.get("error"))[:500],
                                           "ajan": agent})
            return result
        self.svc.audit.record(
            "localrepo.commit_push",
            f"{p['name']}: {'commit edildi, ' if result.get('committed') else ''}"
            f"{'pull yapıldı, ' if result.get('pulled') else ''}push edildi ({audit.get('branch')})",
            actor_type="user", actor=actor, entity_type="project", entity_id=project_id, project_id=project_id,
            risk="C",
            details={"dal": audit.get("branch"), "upstream": audit.get("upstream"),
                     "committed": result.get("committed"), "pulled": result.get("pulled"),
                     "cekilen": audit.get("behind"), "dosya_sayisi": audit.get("dirty_count"),
                     "onceki_ahead": audit.get("ahead"),
                     "mesaj": message if result.get("committed") else None, "ajan": agent,
                     "atlanan_gizli": audit.get("skipped_secrets")})
        self.svc.bus.publish("localrepo.pushed", {"project_id": project_id})
        self.svc.coolify.kick(project_id)
        return result

    def commit_push_at(self, p: dict[str, Any], *, message: str) -> dict[str, Any]:
        """Veritabanına dokunmaz (ajanda da çalışır); `audit`: denetim kaydına yazılacak ayrıntı."""
        path = Path(p["local_repo_path"])
        result: dict[str, Any] = {"name": p["name"], "committed": False, "pulled": False, "pushed": False}

        def fail(stage: str, err: str) -> dict[str, Any]:
            err = re.sub(r"([a-zA-Z][a-zA-Z0-9+.-]*://)[^/@\s]*@", r"\1", err)
            return {**result, "ok": False, "error": f"{stage} başarısız: {err[:300]}",
                    "audit": {"stage": stage, "error": err[:500]}}

        if _is_new(self.status(p)):
            return {**result, "ok": False, "error": "Depoda henüz commit yok. İlk commit'i oluşturup uzak depoya bir"
                                                    " kez gönderdikten sonra buradan devam edebilirsiniz."}
        if (path / ".git").exists() and (err := self._fetch(path)):
            return fail("fetch", err)
        st = self.status(p)
        if st["error"]:
            return {**result, "ok": False, "error": st["error"]}
        if not st["pending"]:
            return {**result, "ok": True, "note": "Bekleyen değişiklik yok"}
        if st["dirty_count"]:
            code, _, err = _git(path, ["add", "-A"])
            if code != 0:
                return fail("git add", err)
            if secrets := staged_secrets(path):
                # Gizli dosyalar hazırlıktan çıkarılır (diskte kalır, commit edilmez); depodaki diğer değişiklikler
                # ve bekleyen commit'ler yine gönderilir — tek dosya yüzünden bütün depo takılı kalmaz.
                _git(path, ["reset", "-q", "--", *secrets])
                listed = ", ".join(secrets[:5]) + (f" (+{len(secrets) - 5})" if len(secrets) > 5 else "")
                result["blocked_secrets"] = secrets
                result["warning"] = (f"Gizli olabilecek dosya commit edilmedi: {listed}. Dosyayı .gitignore'a "
                                     "ekleyin ya da depodan çıkarın.")
            if _git(path, ["diff", "--cached", "--quiet"])[0] != 0:
                code, out, err = _git(path, ["commit", "-m", message])
                if code != 0:
                    return fail("commit", err or out)
                result["committed"] = True
            elif not (st["ahead"] or st["behind"]):
                if not secrets:
                    return fail("commit", "Commit edilecek değişiklik yok")
                return {**result, "ok": False, "error": result["warning"],
                        "audit": {"stage": "gizli dosya denetimi", "error": f"engellenen: {listed}"}}
        if st["behind"]:
            if err := self._pull(path):
                return fail("pull", err)
            result["pulled"] = True
        code, _, err = _git(path, ["push"], timeout=180)
        if code != 0:
            return fail("push", _short(err))
        result["pushed"] = True
        return {**result, "ok": True,
                "audit": {"stage": "push", "branch": st["branch"], "upstream": st["upstream"], "behind": st["behind"],
                          "dirty_count": st["dirty_count"], "ahead": st["ahead"],
                          "skipped_secrets": result.get("blocked_secrets")}}

    def commit_push_all(self, *, message: str = DEFAULT_MESSAGE, actor: str = "kullanici") -> list[dict[str, Any]]:
        """Aynı sunucudaki projeler sırayla push edilir: sıradaki, öncekinin deploy'u bitince (deployqueue.py)."""
        rows = [r for r in self.pending() if r["pending"] and not r["error"]]
        return self.svc.deploy_queue.run_all(rows, message=message, actor=actor)

    # ==== ajan tarafı: bu bilgisayardaki çalışma kopyaları (Faz 44) ==============================================
    def agent_repos(self) -> dict[str, Path]:
        """Bu bilgisayarın sunucuya bildirdiği depolar: proje kısa adı → klasör. Önce ajan ayarındaki eşleme
        (`agent.repo_paths`), sonra bu bilgisayardaki PCC projelerinin klasörleri. Yalnız var olan git depoları."""
        out: dict[str, Path] = {}
        for r in self.svc.db.query(self._SELECT + " WHERE p.status != 'archived'"):
            if r["local_repo_path"] and r["slug"]:
                out[r["slug"]] = Path(r["local_repo_path"])
        for slug, path in dict(self.svc.settings.get("agent.repo_paths") or {}).items():
            out[slug] = Path(path)
        return {s: p for s, p in out.items() if caps.repo_slug(caps.repo_cap(s)) and (p / ".git").exists()}

    def agent_project(self, slug: str) -> dict[str, Any]:
        """Ajanın yürüttüğü çağrı için sanal proje kaydı (kimlik sunucudaki değil, yalnız görüntü için)."""
        path = self.agent_repos().get(slug)
        if path is None:
            raise ProjectError(f"'{slug}' projesinin klasörü bu bilgisayarda tanımlı değil")
        row = self.svc.db.one("SELECT id, name FROM projects WHERE slug=?", (slug,))
        return {"id": row["id"] if row else 0, "slug": slug, "name": row["name"] if row else slug,
                "local_repo_path": str(path)}

    def map_agent_repo(self, slug: str, path: str | None) -> dict[str, Any]:
        """Sunucudaki bir projeyi bu bilgisayardaki klasöre bağlar (`path=None`: bağı kaldırır). Yol yalnız bu
        bilgisayarın ayarında durur."""
        if caps.repo_slug(caps.repo_cap(slug)) is None:
            raise ProjectError("Geçersiz proje kısa adı")
        mapping = dict(self.svc.settings.get("agent.repo_paths") or {})
        info: dict[str, Any] = {}
        if path is None:
            mapping.pop(slug, None)
        else:
            folder = Path(path.strip().strip('"'))
            info = inspect_folder(folder)
            mapping[slug] = str(folder)
        self.svc.settings.update({"agent.repo_paths": mapping})
        self.svc.audit.record("agent_client.repo_map",
                              f"Ajan: {slug} {'klasörü tanıtıldı' if path else 'klasör bağı kaldırıldı'}",
                              actor_type="user", actor="kullanici", entity_type="agent_client", entity_id=slug,
                              details={"path": mapping.get(slug)})
        return {"ok": True, "slug": slug, "path": mapping.get(slug), **info}

    # ==== sunucu tarafı: kişinin ajanı üzerinden =============================================================
    def _me(self) -> int | None:
        return user_id_of(self.svc, actor_name())

    def _on_agent(self, project_id: int, method: str, args: dict[str, Any], what: str, *,
                  timeout: float = 400) -> tuple[dict[str, Any], dict[str, Any]]:
        p = self.svc.db.one("SELECT id, slug, name FROM projects WHERE id=?", (project_id,))
        if not p or not access.can_see(self.svc.db, project_id):
            raise ProjectError("Proje bulunamadı ya da bu projenin üyesi değilsiniz")
        info: dict[str, Any] = {}
        try:
            out = self.svc.hub.call(method, {"slug": p["slug"], **args}, needs=(caps.repo_cap(p["slug"]),),
                                    user_id=self._me(), title_tr=f"{p['name']}: {what}", timeout=timeout,
                                    claim_wait=20, on_claimed=info.update)
        except AgentUnavailable as exc:
            # Deploy sırası bu durumda bir süre yeniden dener (sunucu yeni başladı, ajan henüz bağlanmadı).
            return {"name": p["name"], "ok": False, "error": str(exc), "agent_unavailable": True}, p
        except AgentCallError as exc:
            return {"name": p["name"], "ok": False, "error": f"Ajan: {exc}"}, p
        out = dict(out or {})
        out["agent_name"] = info.get("name")
        return out, p

    def _overview_agents(self, *, fetch: bool) -> dict[str, Any]:
        rows = self.svc.db.query("SELECT p.id, p.slug, p.name FROM projects p" + self._VISIBLE)  # noqa: S608
        allowed = access.visible_projects(self.svc.db)
        rows = [r for r in rows if allowed is None or r["id"] in allowed]
        uid = self._me()
        agents = self.svc.hub.agents_for(uid) if uid is not None else []
        groups: dict[int, list[dict[str, Any]]] = {}
        for r in rows:
            cap = caps.repo_cap(r["slug"])
            if (a := next((a for a in agents if cap in a["caps"]), None)) is not None:
                groups.setdefault(a["agent_id"], []).append(r)
        names = {a["agent_id"]: a["name"] for a in agents}
        repos: list[dict[str, Any]] = []
        for aid, projs in groups.items():
            try:
                res = self.svc.hub.call("repo.pending", {"slugs": [p["slug"] for p in projs], "fetch": fetch},
                                        needs=[caps.repo_cap(p["slug"]) for p in projs], agent_id=aid,
                                        title_tr="Yayın Merkezi: depo durumu", timeout=240, claim_wait=15)
                by_slug = {x.get("slug"): x for x in (res or {}).get("repos") or []}
                error = "Ajan bu depoyu bildirmedi"
            except (AgentUnavailable, AgentCallError) as exc:
                by_slug, error = {}, str(exc)
            for p in projs:
                row = dict(by_slug.get(p["slug"]) or _blank_row(error))
                row.update(project_id=p["id"], slug=p["slug"], name=p["name"], agent_id=aid,
                           agent_name=names.get(aid))
                repos.append(row)
        covered = {r["project_id"] for r in repos}
        return {"repos": repos, "unconfigured": [{"project_id": r["id"], "name": r["name"]}
                                                 for r in rows if r["id"] not in covered],
                "hidden": self.hidden(), "mode": "agent",
                "agents": [{"agent_id": a["agent_id"], "name": a["name"]} for a in agents]}

    def _add_folder_agent(self, path: str, *, project_id: int | None, name: str | None,
                          actor: str) -> dict[str, Any]:
        uid = self._me()
        if uid is None:
            raise ProjectError("Klasörün hangi bilgisayarda olduğu bilinmiyor")
        me = current_user.get()
        if project_id is None and me is not None and me.role != "admin":
            raise ProjectError("Yeni proje yalnız yönetici tarafından açılır; var olan bir projeyi seçin")
        title = "Yayın Merkezi: klasör tanıtma"
        try:
            info = self.svc.hub.call("repo.inspect", {"path": path}, user_id=uid, title_tr=title, timeout=60,
                                     claim_wait=15)
            if project_id is None:
                conn = _repo_conn(info)
                project = self.svc.projects.create(
                    {"name": (name or str(info.get("folder_name") or "")).strip() or "Yeni proje",
                     "connections": [conn]}, actor=actor)
                project_id = int(project["id"])
            elif not access.can_see(self.svc.db, project_id):
                raise ProjectError("Proje bulunamadı ya da bu projenin üyesi değilsiniz")
            slug = self.svc.db.scalar("SELECT slug FROM projects WHERE id=?", (project_id,))
            if not slug:
                raise ProjectError("Proje bulunamadı")
            self.svc.hub.call("repo.map", {"slug": slug, "path": path}, user_id=uid, agent_id=None,
                              title_tr=title, timeout=60, claim_wait=15)
        except (AgentUnavailable, AgentCallError) as exc:
            raise ProjectError(str(exc)) from exc
        with self.svc.db.tx() as c:
            c.execute("UPDATE projects SET release_hidden=0 WHERE id=?", (project_id,))
        self.svc.audit.record("localrepo.add_folder", f"Proje klasörü kişinin bilgisayarında tanıtıldı ({slug})",
                              actor_type="user", actor=actor, entity_type="project", entity_id=project_id,
                              project_id=project_id, risk="A")
        return {"ok": True, "project_id": project_id}

    def unmap_agent(self, project_id: int, *, actor: str = "kullanici") -> dict[str, Any]:
        """Sunucu kipi: projenin bu kişinin bilgisayarındaki klasör bağını kaldırır (klasöre dokunulmaz)."""
        result, p = self._on_agent(project_id, "repo.unmap", {}, "klasör bağını kaldır", timeout=60)
        if result.get("ok"):
            self.svc.audit.record("localrepo.unmap", f"{p['name']}: klasör bağı kaldırıldı", actor_type="user",
                                  actor=actor, entity_type="project", entity_id=project_id, project_id=project_id,
                                  risk="A", details={"ajan": result.get("agent_name")})
        return result


def _blank_row(error: str | None) -> dict[str, Any]:
    return {"path": None, "branch": None, "dirty_count": 0, "dirty_files": [], "ahead": 0, "behind": 0,
            "upstream": None, "upstream_sha": None, "remote_repo": None, "no_commits": False, "error": error,
            "pending": False, "fetched": False, "fetch_error": None}


def _is_new(row: dict[str, Any]) -> bool:
    """Hiç commit'i ve uzak takip dalı olmayan yeni depo."""
    return bool(row["no_commits"] and not row["upstream"])


def strip_userinfo(url: str) -> str:
    """`https://kullanici:ghp_…@github.com/…` → `https://github.com/…`: adrese gömülü belirteç veritabanına,
    denetim kaydına ve arayüze girmez."""
    return re.sub(r"^([a-zA-Z][a-zA-Z0-9+.-]*://)[^/@\s]*@", r"\1", url.strip())


def inspect_folder(folder: Path) -> dict[str, Any]:
    if not folder.is_absolute() or not (folder / ".git").exists():
        raise ProjectError(f"Bu klasör bir git deposu değil: {folder}")
    code, url, _ = _git(folder, ["remote", "get-url", "origin"])
    url = strip_userinfo(url) if code == 0 else url
    # Git izleme (gitwatch) https adresi + varsayılan dal ister; dal origin/HEAD'den, yoksa main/master'dan.
    branch = None
    code_b, head, _ = _git(folder, ["symbolic-ref", "--short", "refs/remotes/origin/HEAD"])
    if code_b == 0 and head.startswith("origin/"):
        branch = head.removeprefix("origin/")
    else:
        for cand in ("main", "master"):
            if _git(folder, ["rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{cand}"])[0] == 0:
                branch = cand
                break
    return {"remote_url": url if code == 0 and url else None, "folder_name": folder.name, "default_branch": branch}


def _repo_conn(info: dict[str, Any], **extra: Any) -> dict[str, Any]:
    """Yeni projenin repo bağlantısı; varsayılan dal yalnız https uzak adresle yazılır (git izleme bunu ister)."""
    config: dict[str, Any] = {**extra, "remote_url": info.get("remote_url")}
    url = str(info.get("remote_url") or "")
    if url.startswith("https://") and info.get("default_branch"):
        config["default_branch"] = info["default_branch"]
    return {"kind": "repo", "config": config}


def dirty_paths(path: Path) -> set[str]:
    """Commit edilmemiş dosyalar (yeniden adlandırmada yeni ad)."""
    code, out, _ = _git(path, ["status", "--porcelain=v1"])
    if code != 0:
        return set()
    return {ln[3:].strip('"').split(" -> ")[-1] for ln in out.splitlines() if len(ln) > 3}


def commit_detail_at(path: Path, sha: str) -> dict[str, Any]:
    out: dict[str, Any] = {"sha": sha, "found": False, "github_url": None}
    if not re.fullmatch(r"[0-9a-fA-F]{4,40}", sha):
        return {**out, "reason": "Geçersiz commit kimliği"}
    code, url, _ = _git(path, ["remote", "get-url", "origin"])
    repo = normalize_repo(url) if code == 0 else None
    if repo:
        out["github_url"] = f"https://github.com/{repo}/commit/{sha}"
    sep = "\x1f"
    code, info, _ = _git(path, ["show", "-s", f"--format=%H{sep}%an{sep}%ae{sep}%aI{sep}%cn{sep}%cI{sep}%B", sha])
    if code != 0 or not info:
        return {**out, "reason": "Commit bu bilgisayardaki depoda yok (henüz çekilmemiş ya da başka depoda)"}
    full, an, ae, ad, cn, cd, body = (info.split(sep, 6) + [""] * 7)[:7]
    code, stat, _ = _git(path, ["show", "--numstat", "--format=", sha])
    files = []
    for line in stat.splitlines()[:300]:
        parts = line.split("\t", 2)
        if len(parts) == 3:
            files.append({"path": parts[2], "added": None if parts[0] == "-" else int(parts[0]),
                          "deleted": None if parts[1] == "-" else int(parts[1])})
    if repo:
        out["github_url"] = f"https://github.com/{repo}/commit/{full}"
    return {**out, "found": True, "sha": full, "author": an, "author_email": ae, "authored_at": ad,
            "committer": cn, "committed_at": cd, "message": body.strip(), "files": files}
