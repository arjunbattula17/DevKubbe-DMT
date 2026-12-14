# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Kurulum sayfası (Faz 83): yeni bir bilgisayarda DevKubbe'yi başlıklar hâlinde, tek tek kurmak için çekirdek tarafı.

Bu modül yalnız bu sayfaya özgü adımları yapar; var olan sistemler (Google/GSC, Coolify, Claude, kurallar) kendi
uç noktalarıyla çalışır ve arayüz onları aynı sayfada bir araya getirir. Burada:

- `pick_folder`: Windows klasör seçme penceresi (yalnız masaüstü; kullanıcı tıklayınca açılır).
- `inspect_folder`: seçilen klasörden proje adı, alan adı adayları, git bilgisi (SALT-OKUNUR; klasöre yazılmaz,
  ağ kullanılmaz).
- `add_project`: klasörü proje olarak ekler ve (alan adı varsa) ilk taramayı kuyruğa koyar: tarama bitince kurallar
  bulguları üretir ve paneller dolar. Sunucuya/siteye yalnız bilinen tarayıcı kurallarıyla (robots.txt, 1 sn aralık)
  GET gider; kullanıcı düğmeye bastığı için "onaylı" sayılır.
- `status`: kurulumun ölçülmüş durumu. Taranmamış ya da ölçülmemiş şey "tamam" gösterilmez (kural 6).
"""

from __future__ import annotations

import base64
import shutil
import subprocess
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pcc.discovery import _stack, domain_hints, run_git
from pcc.localrepo import _repo_conn, inspect_folder
from pcc.projects import ProjectError, normalize_host, slugify

if TYPE_CHECKING:
    from pcc.services import Services

_MAX_DOMAIN_CANDIDATES = 6

# PowerShell'de klasör seçme penceresi. Sahip pencere "her zaman üstte" olduğundan pencere uygulamanın arkasında
# kalmaz. Çıktı UTF-8'dir; iptal edilirse boştur.
_PICK_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Windows.Forms
$owner = New-Object System.Windows.Forms.Form
$owner.TopMost = $true
$owner.ShowInTaskbar = $false
$owner.Opacity = 0
$owner.StartPosition = 'CenterScreen'
$owner.Show()
$dialog = New-Object System.Windows.Forms.FolderBrowserDialog
$dialog.Description = 'DevKubbe: projenin klasörünü seçin'
$dialog.ShowNewFolderButton = $false
try {
  if ($dialog.ShowDialog($owner) -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output $dialog.SelectedPath }
} finally { $owner.Close() }
"""


class SetupError(ProjectError):
    """Kullanıcıya gösterilecek Türkçe hata (400)."""


class Setup:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self._pick_lock = threading.Lock()

    def _desktop_only(self) -> None:
        if self.svc.cfg.server:
            raise SetupError("Klasör seçmek ve proje klasörü eklemek yalnız masaüstü uygulamasında yapılır; "
                             "sunucuda projeyi alan adıyla ekleyin")

    # --- klasör seçme -----------------------------------------------------------------------------
    def pick_folder(self) -> dict[str, Any]:
        """Windows klasör seçme penceresini açar; seçilen yolu döndürür (iptalde `path: None`)."""
        self._desktop_only()
        if not self._pick_lock.acquire(blocking=False):
            raise SetupError("Klasör seçme penceresi zaten açık")
        try:
            encoded = base64.b64encode(_PICK_SCRIPT.encode("utf-16-le")).decode("ascii")
            try:
                out = subprocess.run(
                    ["powershell", "-NoProfile", "-NonInteractive", "-STA", "-ExecutionPolicy", "Bypass",
                     "-EncodedCommand", encoded],
                    stdin=subprocess.DEVNULL, capture_output=True, timeout=900, check=False,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise SetupError(f"Klasör seçme penceresi açılamadı ({type(exc).__name__}); yolu elle yazın") from exc
            if out.returncode != 0:
                raise SetupError("Klasör seçme penceresi açılamadı; yolu elle yazın")
            path = out.stdout.decode("utf-8", errors="replace").strip().splitlines()
            return {"path": path[-1].strip() if path else None}
        finally:
            self._pick_lock.release()

    # --- klasörü incele ---------------------------------------------------------------------------
    def inspect_folder(self, path: str) -> dict[str, Any]:
        self._desktop_only()
        folder = self._folder(path)
        is_git = (folder / ".git").exists()
        git: dict[str, Any] = {}
        if is_git:
            try:
                git = inspect_folder(folder)
            except ProjectError:
                git = {}
        hosts = domain_hints(folder)
        candidates = [{"host": h, "hits": n} for h, n in hosts.most_common(_MAX_DOMAIN_CANDIDATES)]
        existing = {r["host"]: r["project_id"] for r in self.svc.db.query("SELECT host, project_id FROM project_hosts")}
        for c in candidates:
            c["exists_in"] = existing.get(c["host"])
        name = folder.name.replace("-", " ").replace("_", " ").strip() or folder.name
        return {
            "path": str(folder), "folder": folder.name, "name": name[:1].upper() + name[1:],
            "is_git": is_git, "remote_url": git.get("remote_url"), "branch": git.get("default_branch"),
            "dirty": len((run_git(folder, "status", "--porcelain=v1", timeout=40) or "").splitlines()) if is_git else 0,
            "stack": _stack(folder), "domains": candidates,
            "suggested_domain": next((c["host"] for c in candidates if c["exists_in"] is None), None),
        }

    @staticmethod
    def _folder(path: str) -> Path:
        folder = Path((path or "").strip().strip('"'))
        if not folder.is_absolute():
            raise SetupError("Klasör yolu tam yol olmalı (ör. C:\\projeler\\site)")
        if not folder.is_dir():
            raise SetupError(f"Klasör bulunamadı: {folder}")
        return folder

    # --- proje ekle + analiz ----------------------------------------------------------------------
    def add_project(self, path: str, *, name: str | None = None, domain: str | None = None,
                    actor: str = "kullanici") -> dict[str, Any]:
        """Klasörü proje olarak ekler. Alan adı verilirse ilk tarama kuyruğa konur; verilmezse proje yine eklenir
        (git deposuysa yayın/içerik özellikleri çalışır) ama dış tarama için alan adı gerektiği açıkça söylenir."""
        self._desktop_only()
        folder = self._folder(path)
        host = normalize_host(domain) if domain and domain.strip() else None
        if host:
            owner = self.svc.db.one(
                "SELECT p.id, p.name FROM project_hosts h JOIN projects p ON p.id=h.project_id WHERE h.host=?", (host,))
            if owner:
                raise SetupError(f"Bu alan adı zaten '{owner['name']}' projesinde kayıtlı")
        repo_path = str(folder)
        taken = self.svc.db.one(
            "SELECT p.id, p.name FROM project_connections c JOIN projects p ON p.id=c.project_id"
            " WHERE c.kind='repo' AND json_extract(c.config_json, '$.path')=? AND p.status<>'archived'", (repo_path,))
        if taken:
            raise SetupError(f"Bu klasör zaten '{taken['name']}' projesine bağlı")
        title = (name or folder.name).strip() or folder.name
        connections: list[dict[str, Any]] = []
        is_git = (folder / ".git").exists()
        if is_git:
            connections.append(_repo_conn(inspect_folder(folder), path=repo_path))
        base = slugify(title)
        if len(base) < 2:  # kısa ad en az 2 karakter
            base = f"proje-{base}"
        slug = base
        for i in range(2, 100):
            if not self.svc.db.one("SELECT 1 FROM projects WHERE slug=?", (slug,)):
                break
            slug = f"{base[:55]}-{i}"
        project = self.svc.projects.create(
            {"name": title, "slug": slug, "primary_domain": host, "connections": connections}, actor=actor)
        project_id = int(project["id"])
        job_id: int | None = None
        if host:
            job_id, _ = self.svc.queue.enqueue(
                "crawl.project", project_id=project_id, payload={"project_id": project_id},
                dedupe_key=f"crawl.project:{project_id}", title_tr=f"{project['name']}: ilk analiz (kurulum)")
        self.svc.audit.record(
            "setup.add_project", f"Kurulum: klasör proje olarak eklendi: {project['name']}", actor_type="user",
            actor=actor, project_id=project_id, entity_type="project", entity_id=project_id,
            details={"git": is_git, "alan_adi": host, "tarama_isi": job_id})
        notes: list[str] = []
        if not host:
            notes.append("Alan adı verilmedi: dış tarama yapılamaz. Proje ayrıntısından alan adını ekleyin.")
        if not is_git:
            notes.append("Klasör git deposu değil: yayın ve içerik özellikleri kapalı, yalnız site taraması çalışır.")
        return {"project_id": project_id, "slug": project["slug"], "name": project["name"], "job_id": job_id,
                "crawl_started": job_id is not None, "git": is_git, "notes_tr": notes}

    # --- durum ------------------------------------------------------------------------------------
    def status(self) -> dict[str, Any]:
        """Kurulumun ölçülmüş durumu. Alan yoksa ölçülmedi demektir."""
        projects = []
        for p in self.svc.projects.list():
            run = self.svc.db.one(
                "SELECT r.status, r.started_at, r.finished_at FROM crawl_runs r, json_each(r.project_ids_json) j"
                " WHERE j.value=? ORDER BY r.id DESC LIMIT 1", (p["id"],))
            pages = int(self.svc.db.scalar("SELECT count(*) FROM pages WHERE project_id=?", (p["id"],)) or 0)
            findings = int(self.svc.db.scalar(
                "SELECT count(*) FROM findings WHERE project_id=? AND status IN ('open', 'reopened')",
                (p["id"],)) or 0)
            if not p["primary_domain"]:
                analysis = "no_domain"
            elif run is None:
                analysis = "not_crawled"
            elif run["status"] == "running":
                analysis = "running"
            elif run["status"] in ("completed", "partial"):
                analysis = "done"
            else:
                analysis = "failed"
            projects.append({"id": p["id"], "name": p["name"], "domain": p["primary_domain"],
                             "repo": bool(p.get("repo_path") or p.get("local_repo_path")), "analysis": analysis,
                             "pages": pages, "open_findings": findings,
                             "last_crawl_at": run["finished_at"] or run["started_at"] if run else None})
        return {"desktop": not self.svc.cfg.server, "projects": projects,
                "rules": self.svc.strategies.setup_status(), "tools": self.tools()}

    def tools(self) -> dict[str, Any]:
        """Bu bilgisayardaki araçlar (yalnız varlık; çalıştırılmaz). Sunucu kipinde araçlar kullanıcının bilgisayarında
        olduğundan sunucudaki durum yanıltıcı olurdu: boş döner ("ölçülemedi", kural 6)."""
        out: dict[str, Any] = {}
        if self.svc.cfg.server:
            return out
        for key, exe in (("claude", "claude"), ("git", "git"), ("ollama", "ollama"), ("chrome", "chrome")):
            found = shutil.which(exe)
            out[key] = {"found": bool(found)}
        return out
