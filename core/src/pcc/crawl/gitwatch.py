# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Git izleme: main/master'a push = canlıya deploy. PCC'nin kendi salt-okunur kopyası (bare, blobsuz) tutulur.

- Kopya: <veri>/data/git/<proje>.git — yalnızca varsayılan dal, dosya içerikleri indirilmez (blob:none);
  değişen dosya adları için ağaçlar yeterlidir. Kullanıcının repolarına dokunulmaz, GitHub'a hiçbir şey yazılmaz
  (yalnızca fetch). Kimlik bilgisi sorulmaz (etkileşimsiz); yoksa hata kaydedilir.
- Yeni commit → deploy sürüyor kabul edilir: commit zamanından itibaren `crawl.deploy_quiet_minutes` boyunca
  projede tarama yapılmaz; ardından değişen dosyalarla eşleşen sayfalar yeniden kontrol edilir (crawl.pages).
- Eşleme (sezgisel, gerekçesi kaydedilir): içerik dosyası (ör. blogs/umre-rehberi.md) → son parçası aynı olan
  sayfalar; App Router rotası (app/blog/[slug]/page.tsx) → o yolun altındaki sayfalar; genel dosya (layout,
  bileşen, stil, paket, yapılandırma) → tüm site.
- Faz 43 (ekip): commit kişiye bağlanır — GitHub'ın doğruladığı push hesabı (`crawl/github.push_activity`) commit
  e-postasından önceliklidir; eşleşmeyen yazar "tanınmayan yazar" kalır. İletideki `PCC-<id>` aynı projenin
  görevine bağlanır; SÜRÜYOR/TAMAMLANDI görev YAYINDA'ya geçer, ilk canlı doğrulama deploy beklemesinden sonra.
  Sunucuda depoya salt-okunur belirteçle erişilir ve takvim/blog için ana dalın kopyası çıkarılır
  (`crawl/gitsnapshot`).
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
from datetime import timedelta
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any

from pcc.i18n import tr_int
from pcc.timeutil import iso, now_iso, parse_iso, utcnow

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext
    from pcc.services import Services

log = logging.getLogger("pcc.crawl.git")
MAX_COMMITS = 50
# Deploy sonrası kontrol gündüz çalışır: sunucu yükü sınırlı tutulur, tamamı gece taramasında kontrol edilir.
MAX_RECHECK = 100            # rota/içerik değişikliği: en çok bu kadar sayfa
MAX_RECHECK_GLOBAL = 20      # şablon/bileşen/paket değişikliği: temsilci örnek
MAX_REASONS = 5              # bildirimde gösterilen gerekçe sayısı; kalanı "+N değişiklik daha"
_GLOBAL = re.compile(
    r"(^|/)(package\.json|pnpm-lock\.yaml|package-lock\.json|yarn\.lock|next\.config\.[cm]?[jt]s|middleware\.[jt]s|"
    r"tailwind\.config\.[cm]?[jt]s|postcss\.config\.[cm]?[jt]s|tsconfig\.json)$"
    r"|(^|/)(components|lib|styles|hooks|utils|ui)/"
    r"|(^|/)app/(\([^/]+\)/)*(layout|template|globals?|not-found|error)\.[jt]sx?$"
    r"|\.(css|scss)$", re.I)
_CONTENT = re.compile(r"\.(md|mdx|markdown|json|ya?ml|html?)$", re.I)
_APP_ROUTE = re.compile(r"(^|/)app/(.+)/(page|route)\.[jt]sx?$", re.I)


def _env(extra: dict[str, str] | None = None) -> dict[str, str]:
    return {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "GIT_OPTIONAL_LOCKS": "0",
            **(extra or {})}


def git_bytes(args: list[str], *, timeout: int = 180, env: dict[str, str] | None = None) -> tuple[int, bytes, str]:
    """git çağrısı (ham çıktı). `env`: ek ortam (ör. GitHub belirteci başlığı, bkz. crawl/github.git_env)."""
    try:
        # stdin miras alınmaz: çekirdeğin stdin'i kabuk kontrol kanalıdır ve bir iş parçacığı onu okurken
        # Git for Windows açılışta bu boruyu sorgularken kilitlenir (her çağrı zaman aşımına düşerdi).
        # autoDetach kapalı: fetch sonrası `gc --auto`/`maintenance --auto` arka plana ayrılırsa çekirdekten kopar;
        # sunucu konteynerinde zombi süreç olarak birikip süreç sınırını doldurmuştu (2026-11-19, 242 zombi git).
        out = subprocess.run(["git", "-c", "core.fsmonitor=false", "-c", "protocol.file.allow=never",
                              "-c", "gc.autoDetach=false", "-c", "maintenance.autoDetach=false", *args],
                             stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout, env=_env(env),
                             check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, b"", f"{type(exc).__name__}"
    return out.returncode, out.stdout, out.stderr.decode("utf-8", errors="replace").strip()


def git(args: list[str], *, timeout: int = 180, env: dict[str, str] | None = None) -> tuple[int, str, str]:
    code, out, err = git_bytes(args, timeout=timeout, env=env)
    return code, out.decode("utf-8", errors="replace").strip(), err


def _error_tr(stderr: str) -> str:
    low = stderr.lower()
    if "authentication" in low or "could not read username" in low or "403" in low:
        return "GitHub'a erişilemedi (bu bilgisayarda depo için kimlik bilgisi gerekli)"
    if "not found" in low or ("repository" in low and "exist" in low):
        return "Depo bulunamadı ya da erişim yok"
    if "could not resolve host" in low or "unable to access" in low:
        return "GitHub'a ulaşılamadı (ağ)"
    return f"git hatası: {stderr[:200]}"


def mirror_dir(svc: Services, slug: str) -> Path:
    return svc.paths.data / "git" / f"{slug}.git"


def ensure_mirror(path: Path, remote: str, branch: str, env: dict[str, str] | None = None) -> str | None:
    """Kopya yoksa oluşturur, varsa yalnızca varsayılan dalı günceller. Hata metni döndürür (yoksa None)."""
    if not (path / "HEAD").is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        code, _, err = git(["clone", "--bare", "--filter=blob:none", "--single-branch", "--branch", branch,
                            "--no-tags", remote, str(path)], timeout=600, env=env)
        return None if code == 0 else _error_tr(err)
    code, _, err = git(["-C", str(path), "fetch", "--filter=blob:none", "--no-tags", "--prune", "origin",
                        f"+refs/heads/{branch}:refs/heads/{branch}"], env=env)
    return None if code == 0 else _error_tr(err)


_TASK_CODE = re.compile(r"(?<![\w-])PCC-(\d{1,9})\b", re.I)


def task_codes(text: str) -> list[int]:
    """Commit iletisindeki görev kodları (PCC-123), sırası korunarak, tekrarsız."""
    return list(dict.fromkeys(int(m.group(1)) for m in _TASK_CODE.finditer(text or "")))


def new_commits(path: Path, old: str, new: str) -> list[dict[str, Any]]:
    code, out, _ = git(["-C", str(path), "log", "--first-parent", f"--max-count={MAX_COMMITS}",
                        "--format=%H%x1f%P%x1f%cI%x1f%an%x1f%ae%x1f%s%x1f%b%x1e", f"{old}..{new}"])
    if code != 0 or not out:
        return []
    commits = []
    for rec in out.split("\x1e"):
        rec = rec.strip("\r\n")
        if not rec:
            continue
        sha, parents, when, author, email, subject, body = (rec.split("\x1f") + [""] * 7)[:7]
        parent = parents.split()[0] if parents else None
        files: list[str] = []
        if parent:
            c2, names, _ = git(["-C", str(path), "diff-tree", "--no-commit-id", "--name-only", "-r", parent, sha])
            files = names.splitlines() if c2 == 0 else []
        commits.append({"sha": sha, "parent": parent, "committed_at": when, "author": author,
                        "author_email": email.strip().lower() or None, "subject": subject,
                        "task_ids": task_codes(f"{subject}\n{body}"), "files": files})
    return commits


def pushers(path: Path, activity: list[dict[str, Any]], shas: set[str]) -> dict[str, str]:
    """commit → push yapan GitHub hesabı (repository activity'den). Eşleşmeyen commit sözlükte yer almaz."""
    out: dict[str, str] = {}
    for push in activity:   # yeniden eskiye
        if not push.get("login") or push["after"] not in shas:
            continue        # bu turda görülmeyen (daha eski) push
        out.setdefault(push["after"], push["login"])
        if not push.get("before"):
            continue
        code, revs, _ = git(["-C", str(path), "rev-list", "--first-parent", f"--max-count={MAX_COMMITS}",
                             f"{push['before']}..{push['after']}"])
        if code != 0:
            continue
        for sha in revs.split():
            if sha in shas:
                out.setdefault(sha, push["login"])
    return out


def attribute(svc: Services, commits: list[dict[str, Any]], by_push: dict[str, str]) -> None:
    """Her commit'e PCC kullanıcısı: GitHub'ın doğruladığı push hesabı öncelikli, sonra commit e-postası.
    Eşleşmeyen yazar 'tanınmayan yazar' kalır (kural 6: uydurma eşleme yok)."""
    for cm in commits:
        cm["pusher_login"] = by_push.get(cm["sha"])
        user, how = None, None
        if cm["pusher_login"]:
            user, how = svc.auth.find_by_git(login=cm["pusher_login"]), "github"
        if user is None and cm.get("author_email"):
            user, how = svc.auth.find_by_git(email=cm["author_email"]), "email"
        cm["user"] = user
        cm["attribution"] = how if user else None


def _sample(live: list[dict[str, Any]], limit: int) -> list[str]:
    """Temsilci örnek: ana sayfa, her sayfa tipinden en çok iç bağlantı alan sayfa, sonra en çok bağlantı alanlar."""
    ranked = sorted(live, key=lambda p: (-(p.get("inlinks") or 0), p["url"]))
    chosen: list[str] = [p["url"] for p in ranked if p["path"] == "/"][:1]
    seen_types: set[Any] = set()
    for p in ranked:
        if p.get("page_type") not in seen_types:
            seen_types.add(p.get("page_type"))
            if p["url"] not in chosen:
                chosen.append(p["url"])
    for p in ranked:
        if p["url"] not in chosen:
            chosen.append(p["url"])
    return chosen[:limit]


def affected_urls(pages: list[dict[str, Any]], files: list[str]) -> tuple[list[str], str, bool]:
    """Değişen dosyalar → yeniden kontrol edilecek sayfalar. (adresler, gerekçe, genel dosya mi). Gündüz yükü
    sınırlıdır: sınırı aşan kısım gece taramasında kontrol edilir. Genel dosya (üçüncü değer True) UI kapsamında
    (Faz 28) örnek sayfanın grubundaki tüm sayfaları da "yeniden gerekli" yapar."""
    live = [p for p in pages if p["state"] in ("ok", "redirect")]
    if any(_GLOBAL.search(f) for f in files):
        sample = _sample(live, MAX_RECHECK_GLOBAL)
        note = f"; {tr_int(len(sample))} temsilci sayfa, tamamı gece taramasında" if len(live) > len(sample) else ""
        return sample, f"genel dosya değişti (şablon, bileşen, stil ya da paket){note}", True
    urls: set[str] = set()
    reasons: list[str] = []
    for f in files:
        route = _APP_ROUTE.search(f)
        if route:
            segments = [s for s in route.group(2).split("/") if not (s.startswith("(") and s.endswith(")"))]
            static = []
            for seg in segments:
                if seg.startswith("["):
                    break
                static.append(seg)
            prefix = "/" + "/".join(static)
            matched = [p["url"] for p in live if p["path"] == prefix or p["path"].startswith(prefix.rstrip("/") + "/")]
            urls.update(matched)
            reasons.append(f"rota {prefix}: {tr_int(len(matched))} sayfa")
            continue
        if _CONTENT.search(f):
            stem = PurePosixPath(f).stem.lower()
            if stem in ("index", "readme"):
                continue
            matched = [p["url"] for p in live if p["path"].rstrip("/").rsplit("/", 1)[-1].lower() == stem]
            urls.update(matched)
            if matched:
                reasons.append(f"içerik {stem}: {tr_int(len(matched))} sayfa")
    more = f"; +{tr_int(len(reasons) - MAX_REASONS)} değişiklik daha" if len(reasons) > MAX_REASONS else ""
    reason = "; ".join(reasons[:MAX_REASONS]) + more if reasons else "eşleşen sayfa bulunamadı"
    if len(urls) > MAX_RECHECK:
        chosen = _sample([p for p in live if p["url"] in urls], MAX_RECHECK)
        return sorted(chosen), f"{reason}; ilk {tr_int(MAX_RECHECK)} sayfa şimdi, tamamı gece taramasında", False
    return sorted(urls), reason, False


def _push_activity(remote: str, branch: str, tok: str | None) -> list[dict[str, Any]]:
    """GitHub'ın kaydettiği push'lar. Belirteç yoksa ya da okunamazsa boş: eşleme commit e-postasına düşer."""
    from pcc.crawl import github

    repo = github.repo_of(remote)
    if not tok or repo is None:
        return []
    try:
        return github.push_activity(tok, repo[0], repo[1], branch)
    except github.GitHubError as exc:
        log.info("GitHub push etkinliği okunamadı: %s", exc)
        return []


def _who(cm: dict[str, Any]) -> str:
    user = cm.get("user")
    if user:
        return str(user.get("display_name") or user["username"])
    return f"{cm['author'] or 'bilinmeyen'} (tanınmayan yazar)"


def link_tasks(svc: Services, project_id: int, commits: list[dict[str, Any]], *,
               verify_after: str | None) -> dict[int, str]:
    """PCC-<id> geçen commit'leri görevlere bağlar; açık görevi YAYINDA'ya taşır (SÜRÜYOR → TAMAMLANDI → YAYINDA).
    Başka projenin görevi bağlanmaz; diğer durumlardaki görev yalnız bağlanır. Dönen: görev → yapılan işlem."""
    from pcc.tasks import model as tm

    done: dict[int, str] = {}
    now = now_iso()
    for cm in commits:
        for tid in cm["task_ids"]:
            task = svc.db.one("SELECT project_id FROM tasks WHERE id=?", (tid,))
            if task is None or task["project_id"] != project_id:
                continue
            with svc.db.tx() as c:
                c.execute("INSERT OR IGNORE INTO task_commits(task_id, project_id, sha, subject, author, user_id,"
                          " committed_at, detected_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                          (tid, project_id, cm["sha"], cm["subject"][:300], _who(cm)[:160],
                           cm["user"]["id"] if cm.get("user") else None, cm["committed_at"], now))
            done.setdefault(tid, "bağlandı")
    for tid in list(done):
        task = svc.db.one("SELECT status FROM tasks WHERE id=?", (tid,))
        if task is None or task["status"] not in (tm.IN_PROGRESS, tm.DONE):
            continue
        # commits yeniden eskiye sıralı: görevi anan en yeni commit
        cm = next(c for c in commits if tid in c["task_ids"])
        user = cm.get("user")
        actor, actor_type = (user["username"], "user") if user else ("git-izleme", "system")
        note = f"Ana dala push edildi: {cm['sha'][:7]} · {_who(cm)}"
        try:
            if task["status"] == tm.IN_PROGRESS:
                svc.tasks.transition(tid, tm.DONE, note_tr=note, actor=actor, actor_type=actor_type)
            svc.tasks.transition(tid, tm.DEPLOYED, note_tr=note, actor=actor, actor_type=actor_type,
                                 verify_after=verify_after)
            done[tid] = "yayına alındı"
        except (tm.InvalidTransition, tm.ApprovalRequired) as exc:
            log.info("Görev #%s push ile ilerletilemedi: %s", tid, exc)
    return done


def _record_push(svc: Services, project: dict[str, Any], commits: list[dict[str, Any]], head: str,
                 tasks: dict[int, str]) -> None:
    """Ekip akışı: push kişi adıyla kaydedilir (kişi başına bir kayıt). Tanınmayan yazar sistem kaydıdır."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for cm in commits:
        groups.setdefault(cm["user"]["username"] if cm.get("user") else "", []).append(cm)
    for username, cms in groups.items():
        codes = sorted({t for cm in cms for t in cm["task_ids"] if t in tasks})
        code_s = (" · " + ", ".join(f"PCC-{t}" for t in codes)) if codes else ""
        who = "" if username else f"{_who(cms[0])} · "
        svc.audit.record("repo.push", f"{who}{project['name']} · {tr_int(len(cms))} commit{code_s}",
                         actor_type="user" if username else "system", actor=username or "git-izleme",
                         entity_type="project", entity_id=project["id"], project_id=project["id"],
                         details={"head": head, "commits": [cm["sha"][:12] for cm in cms][:20],
                                  "tasks": {str(t): tasks[t] for t in codes},
                                  "attribution": sorted({cm["attribution"] or "yok" for cm in cms}),
                                  "authors": sorted({cm["author"] for cm in cms})[:10]})


def _rescan_snapshot(svc: Services, project_id: int) -> None:
    """Sunucu: ana dalın kopyası yenilendi — o projenin takvim ve blog kaynağı hemen yeniden okunur (saatlik/15 dk
    tarama beklenmez). Ağ kullanmaz; okuma hatası git izlemeyi durdurmaz."""
    try:
        svc.agenda.resync_project(project_id)
    except Exception:
        log.exception("Takvim kopyadan yeniden okunamadı (proje %s)", project_id)
    try:
        svc.blog.scan(project_id)
        svc.bus.publish("blog.refreshed", {"project_id": project_id})
    except Exception:
        log.exception("Blog kaynağı kopyadan yeniden okunamadı (proje %s)", project_id)


def watch_job(ctx: JobContext) -> dict[str, Any]:
    from pcc.crawl import github, gitsnapshot

    svc = ctx.svc
    quiet = timedelta(minutes=int(svc.settings.get("crawl.deploy_quiet_minutes")))
    tok = github.token(svc)
    summary: dict[str, Any] = {}
    rows = svc.db.query(
        "SELECT p.id, p.slug, p.name, c.config_json FROM projects p JOIN project_connections c ON c.project_id=p.id"
        " WHERE c.kind='repo' AND p.status='active' ORDER BY p.id")
    for r in rows:
        ctx.check_cancel()
        cfg = json.loads(r["config_json"])
        remote, branch = cfg.get("remote_url"), cfg.get("default_branch")
        if not remote or not branch or not str(remote).startswith("https://"):
            continue
        # Sunucuda depoya salt-okunur belirteçle erişilir; masaüstünde kullanıcının kendi git kimlik bilgileri.
        env = github.git_env(tok) if svc.cfg.server and github.repo_of(remote) else {}
        path = mirror_dir(svc, r["slug"])
        state = svc.db.one("SELECT * FROM repo_mirrors WHERE project_id=?", (r["id"],))
        error = ensure_mirror(path, remote, branch, env)
        head = None
        if error is None:
            code, out, err = git(["-C", str(path), "rev-parse", f"refs/heads/{branch}"])
            head = out if code == 0 else None
            error = None if head else _error_tr(err)
        if error and svc.cfg.server and "kimlik bilgisi" in error:
            error = "GitHub'a erişilemedi: Ayarlar'daki GitHub okuma belirteci eksik ya da bu depoya izni yok"
        now = now_iso()
        with svc.db.tx() as c:
            c.execute("INSERT INTO repo_mirrors(project_id, remote_url, default_branch, mirror_path, head_sha,"
                      " last_fetch_at, last_error) VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(project_id) DO UPDATE SET"
                      " remote_url=excluded.remote_url, default_branch=excluded.default_branch,"
                      " mirror_path=excluded.mirror_path, head_sha=coalesce(excluded.head_sha, head_sha),"
                      " last_fetch_at=excluded.last_fetch_at, last_error=excluded.last_error",
                      (r["id"], remote, branch, str(path), head, now, error))
        if error or not head:
            summary[r["name"]] = error
            continue
        if svc.cfg.server:
            # Sunucuda proje klasörü yok: takvim ve blog kaynağı ana dalın salt-okunur kopyasından okunur.
            before = state["snapshot_sha"] if state else None
            if gitsnapshot.refresh(svc, r["id"], r["slug"], path, head, env) is None and before != head:
                _rescan_snapshot(svc, r["id"])
        old = state["head_sha"] if state else None
        if not old or old == head:
            summary[r["name"]] = "değişiklik yok" if old else "ilk kopya alındı"
            continue
        commits = new_commits(path, old, head)
        attribute(svc, commits, pushers(path, _push_activity(remote, branch, tok), {cm["sha"] for cm in commits}))
        files = sorted({f for cm in commits for f in cm["files"]})
        pages = svc.db.query("SELECT url, path, state, page_type, inlinks FROM pages WHERE project_id=?",
                             (r["id"],))
        urls, reason, is_global = affected_urls(pages, files)
        latest = max((parse_iso(cm["committed_at"]) for cm in commits if cm["committed_at"]), default=utcnow())
        quiet_until = latest + quiet if utcnow() - latest < quiet else utcnow()
        job_id = None
        if urls:
            job_id, _ = svc.queue.enqueue("crawl.pages", project_id=r["id"],
                                          payload={"project_id": r["id"], "urls": urls,
                                                   "reason_tr": f"Deploy sonrası kontrol ({head[:7]})"},
                                          dedupe_key=f"recheck:{r['id']}:{head}", run_after=iso(quiet_until),
                                          title_tr=f"{r['name']}: deploy sonrası {len(urls)} sayfa")
        if urls and svc.registry.has("uitest.run"):
            svc.uicoverage.mark_from_commit(r["id"], head, commits[-1]["subject"] if commits else "", urls,
                                            is_global=is_global)
        with svc.db.tx() as c:
            for cm in commits:
                c.execute("INSERT OR IGNORE INTO repo_commits(project_id, sha, parent_sha, committed_at, author,"
                          " subject, files_json, detected_at, recheck_json, author_email, user_id, pusher_login,"
                          " attribution, task_ids_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                          (r["id"], cm["sha"], cm["parent"], cm["committed_at"], cm["author"][:120],
                           cm["subject"][:300], json.dumps(cm["files"][:500], ensure_ascii=False), now,
                           json.dumps({"urls": len(urls), "reason_tr": reason, "job_id": job_id}, ensure_ascii=False),
                           (cm["author_email"] or "")[:200] or None, cm["user"]["id"] if cm["user"] else None,
                           cm["pusher_login"], cm["attribution"], json.dumps(cm["task_ids"][:20])))
            c.execute("UPDATE repo_mirrors SET quiet_until=? WHERE project_id=?", (iso(quiet_until), r["id"]))
        # Deploy takibi hemen sıklaşır (Coolify'ın "çalışan deploy" listesi beklenmez); bitince deploy sonrası
        # zinciri (Coolify.after_deploy) sayfa kontrolünü öne alır.
        svc.coolify.kick(r["id"])
        tasks = link_tasks(svc, r["id"], commits, verify_after=iso(quiet_until))
        _record_push(svc, r, commits, head, tasks)
        people = ", ".join(dict.fromkeys(_who(cm) for cm in commits))
        task_s = (" · görevler: " + ", ".join(f"PCC-{t} ({v})" for t, v in tasks.items())) if tasks else ""
        svc.notifications.create("repo.push", f"{r['name']}: {tr_int(len(commits))} yeni commit (canlıya gidiyor)",
                                 severity="info", project_id=r["id"],
                                 body_tr=f"{people} · {tr_int(len(files))} dosya değişti · {tr_int(len(urls))} sayfa"
                                         f" deploy sonrası kontrol edilecek · {reason}{task_s}")
        summary[r["name"]] = {"commits": len(commits), "files": len(files), "recheck": len(urls),
                              **({"tasks": len(tasks)} if tasks else {})}
    return summary
