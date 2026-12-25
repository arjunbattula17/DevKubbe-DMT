# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 36: "Sorunu çöz" ile açılan kod görevlerini Claude CLI'ye çözdürür (Faz 39'da görünür/etkileşimli
terminale geçildi).

Claude projenin ana klasöründe (kullanıcı kararı — klon kopyası yok) `runner.py`'nin izin listesiyle, ayrı
görünür bir konsol penceresinde çalışır: dosya düzenler, derleme/kontrol komutu çalıştırabilir; kullanıcı
pencerede oturumu izler, izin isteklerini kendisi onaylar/reddeder, görev bitmeden ek talimat yazabilir.
commit/push/silme/dal değişikliği her koşulda yapılamaz (üç katmanlı engel, bkz. runner.py docstring'i).
Sonuç (değişen dosyalar, diff, uyarılar) kullanıcı pencereyi kapatınca burada kaydedilir; PCC'de incelenip
onaylanmadan hiçbir şey push edilmez — "Düzeltmeyi uygula" bu onaydan bağımsız, hâlâ ayrı bir kullanıcı
adımıdır.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pcc.agents import caps
from pcc.agents.hub import AgentCallCancelled, AgentCallError, AgentUnavailable, user_id_of
from pcc.claude import policy
from pcc.claude.package import (
    build_article_prompt,
    build_calendar_prompt,
    build_deploy_fix_prompt,
    build_fix_prompt,
    build_inspect_prompt,
)
from pcc.claude.runner import ClaudeRunCancelled, ClaudeRunError, ClaudeRunTimeout, CliClaudeRunner
from pcc.context import actor_name, current_user, resolve_actor
from pcc.i18n import prompt_language
from pcc.jobs.registry import AgentNeed
from pcc.settings import SettingsError
from pcc.tasks import model as task_model
from pcc.team import access
from pcc.timeutil import now_iso

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext
    from pcc.services import Services

log = logging.getLogger("pcc.claude.fix")

MAIN_BRANCHES = ("main", "master")
MAX_DIFF_CHARS = 300_000
# Faz 77: "Zamanı gelen tüm görevleri yap" bir projenin maddelerini en çok bu kadarlık oturumlara böler (23 maddelik
# tek oturum 30 dakika sınırına takılıp hiçbir sonuç yazmadan kesiliyordu). Takvim oturumunun süresi madde başına
# en az CALENDAR_ITEM_MINUTES dakikadır (genel `claude.fix_timeout_minutes` ayarından kısaysa).
CALENDAR_CHUNK = 5
CALENDAR_AUTO_ACTOR = "otomatik-takvim"  # Faz 98: zamanlanmış başlatmanın denetim kaydındaki adı
CALENDAR_ITEM_MINUTES = 12
# Panel işi (kip `panel`) Google arayüzünü tarayıcıda otomatik kullandırır: Chrome otomasyonuyla aynı deneysel ayara
# bağlıdır. Ayar oturumun sıraya alındığı yerde (sunucu kipinde sunucuda) okunur, ajanda değil.
PANEL_OFF_TR = ("Web paneli işleri (ör. Search Console) tarayıcıyı otomatik kullanır; bu deneysel özellik kapalı olduğu"
                " için başlatılmadı. Açmak için: Ayarlar > Genel > Deneysel özellikler.")
NO_URLS_TR = ("Claude'a gönderilecek adres yok: açık görevlerin örnek adresleri Search Console'dan henüz"
              " okunamadı. Önce 'Raporu şimdi oku'ya basın, adresler göründükten sonra yeniden deneyin.")


# Çalışma türüne göre ajan iş başlığı ve bildirim konusu (Faz 50: deploy, Faz 51: takvim, Faz 64: kuyruk incelemesi).
_ACTION_TR = {"tasks": "Claude ile düzeltme", "deploy": "Deploy hatasını düzelt", "calendar": "Takvim görevi",
              "inspect": "Sayfa incelemesi", "article": "Makale yazımı", "growth": "Büyüme deneyi"}
_SUBJECT_TR = {"tasks": "Claude düzeltmesi", "deploy": "Deploy hatası düzeltmesi", "calendar": "Takvim görevi",
               "inspect": "Claude sayfa incelemesi", "article": "Gündem Radarı makalesi",
               "growth": "Büyüme deneyi"}
# Yeni oturum + auto izin kipi + bitiş işaretiyle kendiliğinden kapanan pencere (Faz 51d): takvim, kuyruk incelemesi
# Gündem Radarı makalesi (Faz 69) ve Büyüme Deneyleri (Faz 80).
_AUTO_KINDS = ("calendar", "inspect", "article", "growth")
# Kirli çalışma kopyasında da çalışan türler: takvim (Faz 77) ve büyüme deneyi (Faz 80; yalnız yazının dosyası
# değişir, dosyanın önceden kirli olup olmadığı `growth.run_finished`'de denetlenir).
_DIRTY_OK_KINDS = ("calendar", "growth")


class ClaudeFixError(ValueError):
    pass


def _calendar_skip_tr(item: dict[str, Any]) -> str | None:
    if item["status"] != "bekliyor":
        return "Bu madde kapanmış"
    if item["mode"] == "yok":
        return ("Bu madde Claude işi değil (kullanıcı kararı, dış panel ya da ölçüm verisi gerekiyor); Claude'un"
                " depoda ya da canlı sitede yapabileceği bir şey yok")
    if item["group"] not in ("overdue", "today"):
        return "Bu maddenin zamanı henüz gelmedi"
    return None


def _env() -> dict[str, str]:
    return {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}


def _git(path: Path, args: list[str], *, timeout: int = 60) -> tuple[int, str, str]:
    try:
        out = subprocess.run(["git", "-C", str(path), *args], stdin=subprocess.DEVNULL, capture_output=True,
                             timeout=timeout, env=_env(), check=False,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, "", f"{type(exc).__name__}"
    # rstrip (yalnız sondan) kullanılır: `git status --porcelain` çıktısında satır başındaki boşluk
    # anlamlıdır (durum kodunun bir parçası); baştan .strip() ilk satırın ilk karakterini yutar.
    return (out.returncode, out.stdout.decode("utf-8", errors="replace").rstrip(),
            out.stderr.decode("utf-8", errors="replace").rstrip())


def _porcelain_paths(out: str) -> list[str]:
    paths = []
    for line in out.splitlines():
        if len(line) < 4:
            continue
        rest = line[3:]
        paths.append(rest.split(" -> ")[-1].strip().strip('"'))
    return paths


class ClaudeFix:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self.db = svc.db
        self.runner = CliClaudeRunner()

    # ==== "Sorunu çöz" sonrası otomatik tetik ==================================================================
    def start(self, project_id: int, *, actor: str = "kullanici", agent_id: int | None = None) -> dict[str, Any]:
        """Ön koşulları denetler; uymazsa iş açmadan Türkçe `skipped_tr` döner (kural 6: sessizce atlama
        olmaz, her zaman açıklanır). Sunucu kipinde (Faz 44) Claude, başlatan kişinin kendi bilgisayarındaki
        ajanda, o bilgisayardaki çalışma kopyasında çalışır."""
        if not self.svc.claude.automation_enabled():
            return {"run_id": None, "skipped_tr": "Claude otomasyonu durduruldu (kill switch açık)"}
        if self.svc.cfg.server:
            return self._start_on_agent(project_id, actor=actor, agent_id=agent_id)
        import shutil as _shutil

        if not _shutil.which("claude"):
            return {"run_id": None, "skipped_tr": "Claude CLI bu bilgisayarda kurulu değil (PATH'te yok)"}
        project = self.svc.projects.get(project_id)
        repo_path = self.svc.localrepo.repo_path(project_id)
        if repo_path is None:
            return {"run_id": None,
                    "skipped_tr": "Projenin bilgisayardaki klasör yolu tanımlı değil (Yayın Merkezi'nden ekleyin)"}
        if not (repo_path / ".git").exists():
            return {"run_id": None, "skipped_tr": f"Klasör bir git deposu değil: {repo_path}"}
        code, branch, _ = _git(repo_path, ["rev-parse", "--abbrev-ref", "HEAD"])
        if code != 0:
            return {"run_id": None, "skipped_tr": "Dal bilgisi okunamadı"}
        if branch not in MAIN_BRANCHES:
            return {"run_id": None, "skipped_tr": f"Ana dalda değil (şu an: {branch}) — DevKubbe başka dala geçmez"}
        active = self._active_run_or_heal(project_id)
        if active is not None:
            # dedupe_key proje başına tek iş kuyruklar (bkz. enqueue çağrısı); bu kontrol olmadan art arda
            # tıklama aynı işi paylaşan, hiç bitmeyen "kuyrukta" kayıtları biriktirirdi (gerçek olay, 2026-10-19
            # canlı denemede görüldü).
            return {"run_id": active,
                    "skipped_tr": f"Bu proje için zaten bir Claude çalışması sürüyor (#{active});"
                                  f" bitmesini bekleyin"}
        tasks = self._open_tasks(project_id)
        if not tasks:
            if self._open_tasks(project_id, with_urls_only=False):
                return {"run_id": None, "skipped_tr": NO_URLS_TR}
            return {"run_id": None, "skipped_tr": "Kod gerektiren açık görev yok"}
        prompt = build_fix_prompt(project["name"], tasks)
        return self._queue_run(project, [t["id"] for t in tasks], prompt, repo_path=str(repo_path), branch=branch,
                               actor=actor, payload={}, title_tr=f"{project['name']}: Claude ile düzeltme")

    def _start_on_agent(self, project_id: int, *, actor: str, agent_id: int | None) -> dict[str, Any]:
        project = self.svc.projects.get(project_id)
        if not access.can_see(self.db, project_id):
            raise ClaudeFixError("Proje bulunamadı ya da bu projenin üyesi değilsiniz")
        user_id = user_id_of(self.svc, actor_name())
        if user_id is None:
            return {"run_id": None, "skipped_tr": "Claude'un hangi kişinin bilgisayarında çalışacağı bilinmiyor"}
        if agent_id is not None and self.db.scalar("SELECT user_id FROM agents WHERE id=? AND revoked_at IS NULL",
                                                   (agent_id,)) != user_id:
            return {"run_id": None, "skipped_tr": "Seçilen ajan sizin bilgisayarınız değil"}
        needs = (caps.CLAUDE, caps.repo_cap(project["slug"]))
        if not self.svc.hub.can_serve(needs, user_id=user_id, agent_id=agent_id):
            return {"run_id": None, "skipped_tr": self.svc.hub.missing_tr(needs, user_id=user_id, agent_id=agent_id)
                    + ". Ayarlar → Yerel ajan'dan bu bilgisayarı bağlayın, Yayın Merkezi'nden projenin klasörünü"
                      " tanıtın; Claude CLI kurulu olmalı."}
        active = self._active_run_or_heal(project_id)
        if active is not None:
            return {"run_id": active, "skipped_tr": f"Bu proje için zaten bir Claude çalışması sürüyor (#{active});"
                                                    f" bitmesini bekleyin"}
        tasks = self._open_tasks(project_id)
        if not tasks:
            if self._open_tasks(project_id, with_urls_only=False):
                return {"run_id": None, "skipped_tr": NO_URLS_TR}
            return {"run_id": None, "skipped_tr": "Kod gerektiren açık görev yok"}
        prompt = build_fix_prompt(project["name"], tasks)
        return self._queue_run(project, [t["id"] for t in tasks], prompt, repo_path=f"ajan:{project['slug']}",
                               branch=None, actor=actor, payload={"user_id": user_id, "agent_id": agent_id},
                               title_tr=f"{project['name']}: Claude ile düzeltme")

    # ==== Faz 50: Yayın Merkezi'nde başarısız deploy için "Sorunu çöz" =========================================
    def _deploy_app_or_skip(self, app_id: int) -> dict[str, Any]:
        """Uygulamayı ve son deploy'unu okur; proje bağlı değilse ya da son deploy `failed` değilse kuru bir
        `skipped_tr` döner (kural 6: "sağlıklı" varsayımı yok, gerçek duruma bakılır)."""
        app = self.svc.coolify.app_with_latest_deployment(app_id)
        if app is None:
            return {"run_id": None, "skipped_tr": "Uygulama bulunamadı (Coolify'dan kaldırılmış olabilir)"}
        if app["project_id"] is None:
            return {"run_id": None, "skipped_tr": "Bu uygulama bir projeye bağlı değil (Yayın Merkezi'nden bağlayın)"}
        deployment = app["latest"]
        if deployment is None or deployment["status"] != "failed":
            return {"run_id": None, "skipped_tr": "Bu uygulamanın son deploy'u başarısız değil"}
        return {"app": app, "deployment": deployment}

    def start_deploy_fix(self, app_id: int, *, actor: str = "kullanici", agent_id: int | None = None) -> dict[str, Any]:
        """`start()`'ın deploy sürümü: GSC görevleri yerine Coolify'daki son başarısız deploy'un hata kaydı
        Claude'a gönderilir. Aynı projede açık bir GSC düzeltmesi sürüyorsa da (`dedupe_key` paylaşımı) burada
        reddedilir — aynı klasörde iki Claude terminali birden açılmasın."""
        if not self.svc.claude.automation_enabled():
            return {"run_id": None, "skipped_tr": "Claude otomasyonu durduruldu (kill switch açık)"}
        found = self._deploy_app_or_skip(app_id)
        if "skipped_tr" in found:
            return found
        app, deployment = found["app"], found["deployment"]
        project_id = int(app["project_id"])
        if self.svc.cfg.server:
            return self._start_deploy_fix_on_agent(project_id, app, deployment, actor=actor, agent_id=agent_id)
        import shutil as _shutil

        if not _shutil.which("claude"):
            return {"run_id": None, "skipped_tr": "Claude CLI bu bilgisayarda kurulu değil (PATH'te yok)"}
        project = self.svc.projects.get(project_id)
        repo_path = self.svc.localrepo.repo_path(project_id)
        if repo_path is None:
            return {"run_id": None,
                    "skipped_tr": "Projenin bilgisayardaki klasör yolu tanımlı değil (Yayın Merkezi'nden ekleyin)"}
        if not (repo_path / ".git").exists():
            return {"run_id": None, "skipped_tr": f"Klasör bir git deposu değil: {repo_path}"}
        code, branch, _ = _git(repo_path, ["rev-parse", "--abbrev-ref", "HEAD"])
        if code != 0:
            return {"run_id": None, "skipped_tr": "Dal bilgisi okunamadı"}
        if branch not in MAIN_BRANCHES:
            return {"run_id": None, "skipped_tr": f"Ana dalda değil (şu an: {branch}) — DevKubbe başka dala geçmez"}
        active = self._active_run_or_heal(project_id)
        if active is not None:
            return {"run_id": active,
                    "skipped_tr": f"Bu proje için zaten bir Claude çalışması sürüyor (#{active});"
                                  f" bitmesini bekleyin"}
        deployment = self._enrich_deployment_log(app_id, deployment)
        prompt = build_deploy_fix_prompt(project["name"], app["short_name"], deployment)
        return self._queue_run(project, [], prompt, repo_path=str(repo_path), branch=branch, actor=actor,
                               payload={}, title_tr=f"{project['name']}: Deploy hatasını düzelt",
                               kind="deploy", app_id=app_id, deployment_uuid=deployment["deployment_uuid"])

    def _enrich_deployment_log(self, app_id: int, deployment: dict[str, Any]) -> dict[str, Any]:
        """Faz 50c: saklanan 12 satırlık kısa özet yerine Coolify'dan canlı, katlanmış adımlar dahil daha
        uzun bir günlük almayı dener (bkz. `Coolify.live_deploy_log`); bulamazsa saklanan özete düşer —
        ilk canlı denemede Claude'un asıl npm/derleme hatasını kendi başına bulmaya çalışırken bağlamı
        doldurup sıkışması ("autocompact thrashing") bu eksik bağlamdan kaynaklanıyordu."""
        richer = self.svc.coolify.live_deploy_log(app_id, deployment["deployment_uuid"])
        return {**deployment, "log_tail": richer} if richer else deployment

    def _start_deploy_fix_on_agent(self, project_id: int, app: dict[str, Any], deployment: dict[str, Any], *,
                                   actor: str, agent_id: int | None) -> dict[str, Any]:
        project = self.svc.projects.get(project_id)
        if not access.can_see(self.db, project_id):
            raise ClaudeFixError("Proje bulunamadı ya da bu projenin üyesi değilsiniz")
        user_id = user_id_of(self.svc, actor_name())
        if user_id is None:
            return {"run_id": None, "skipped_tr": "Claude'un hangi kişinin bilgisayarında çalışacağı bilinmiyor"}
        if agent_id is not None and self.db.scalar("SELECT user_id FROM agents WHERE id=? AND revoked_at IS NULL",
                                                   (agent_id,)) != user_id:
            return {"run_id": None, "skipped_tr": "Seçilen ajan sizin bilgisayarınız değil"}
        needs = (caps.CLAUDE, caps.repo_cap(project["slug"]))
        if not self.svc.hub.can_serve(needs, user_id=user_id, agent_id=agent_id):
            return {"run_id": None, "skipped_tr": self.svc.hub.missing_tr(needs, user_id=user_id, agent_id=agent_id)
                    + ". Ayarlar → Yerel ajan'dan bu bilgisayarı bağlayın, Yayın Merkezi'nden projenin klasörünü"
                      " tanıtın; Claude CLI kurulu olmalı."}
        active = self._active_run_or_heal(project_id)
        if active is not None:
            return {"run_id": active, "skipped_tr": f"Bu proje için zaten bir Claude çalışması sürüyor (#{active});"
                                                    f" bitmesini bekleyin"}
        deployment = self._enrich_deployment_log(app["id"], deployment)
        prompt = build_deploy_fix_prompt(project["name"], app["short_name"], deployment)
        return self._queue_run(project, [], prompt, repo_path=f"ajan:{project['slug']}", branch=None, actor=actor,
                               payload={"user_id": user_id, "agent_id": agent_id},
                               title_tr=f"{project['name']}: Deploy hatasını düzelt",
                               kind="deploy", app_id=app["id"], deployment_uuid=deployment["deployment_uuid"])

    # ==== Faz 51/51b: Kontrol Takvimi'nde zamanı gelen madde için "Görevi yap" / "Zamanı gelen tüm görevleri yap"
    def _panel_off(self, item: dict[str, Any]) -> bool:
        return item["mode"] == "panel" and not self.svc.settings.get("experimental.chrome_automation")

    def start_calendar(self, item_id: int, *, actor: str = "kullanici",
                       agent_id: int | None = None) -> dict[str, Any]:
        """`start()`'ın takvim sürümü: maddenin başlığı/açıklaması/koşulu Claude'a gönderilir. Claude işi olmayan
        ya da zamanı gelmemiş madde için iş açılmaz (arayüz düğmeyi zaten göstermez; burada da denetlenir)."""
        if not self.svc.claude.automation_enabled():
            return {"run_id": None, "skipped_tr": "Claude otomasyonu durduruldu (kill switch açık)"}
        from pcc.agenda.service import AgendaError

        try:
            item = self.svc.agenda.get(item_id)
        except AgendaError as exc:
            raise ClaudeFixError(str(exc)) from exc
        if item["project_id"] is None or not access.can_see(self.db, item["project_id"]):
            raise ClaudeFixError("Takvim maddesi bulunamadı ya da bir projeye bağlı değil")
        skipped = _calendar_skip_tr(item) or (PANEL_OFF_TR if self._panel_off(item) else None)
        if skipped:
            return {"run_id": None, "skipped_tr": skipped}
        return self._start_calendar_project(self.svc.projects.get(item["project_id"]), [item], actor=actor,
                                            agent_id=agent_id)

    def start_calendar_all(self, *, project_id: int | None = None, waiting: bool = False, actor: str = "kullanici",
                           agent_id: int | None = None, user_id: int | None = None) -> dict[str, Any]:
        """Faz 51b: zamanı gelmiş (Gecikmiş/Bugün), Claude'un yapabileceği tüm maddeler. Proje başına tek Claude
        oturumu açılır (o projenin tüm maddeleri tek istemde); oturumlar `claude.calendar_run` işinin ortak
        kaynağı yüzünden sırayla, birer pencere olarak açılır. Son çalışması süren ya da incelemenizi bekleyen
        madde yeniden gönderilmez. `project_id`: yalnız o proje (takvimdeki proje süzgeci). `waiting=True` (Faz 78):
        yalnız Claude'un "senin işin" dediği maddeler — kullanıcı gereğini yapınca hepsini birden yeniden dener.
        Deneysel tarayıcı otomasyonu kapalıysa panel işleri gönderilmez, projenin diğer maddeleri başlar.
        Dönüş: başlatılan ve atlanan projeler (Türkçe gerekçesiyle)."""
        if not self.svc.claude.automation_enabled():
            return {"started": [], "skipped": [{"project_id": None, "project_name": None, "items": 0,
                                                "run_id": None,
                                                "text_tr": "Claude otomasyonu durduruldu (kill switch açık)"}]}
        by_project: dict[int, list[dict[str, Any]]] = {}
        held: dict[int, int] = {}
        panel_off: dict[int, int] = {}
        for item in self.svc.agenda.list(project_id=project_id, status="open")["items"]:
            # Faz 77: Claude'un "kullanıcı işi" dediği madde, kullanıcı bir şey yapana kadar toplu gönderilmez.
            if (not item["claude_ready"] or bool(item.get("claude_waiting")) != waiting
                    or not access.can_see(self.db, item["project_id"])):
                continue
            if self._panel_off(item):
                panel_off[item["project_id"]] = panel_off.get(item["project_id"], 0) + 1
                continue
            run = item.get("claude_run") or {}
            # Faz 77: biten takvim çalışmasının incelemesi beklenmez — Claude'un [SONUÇ] satırları maddeleri zaten
            # kapatır ya da erteler. Yalnız gerçekten süren çalışma maddeyi tutar (işi kuyruktan kalkmış "kuyrukta"
            # kayıt kapatılır; 2026-11-20'de iptal edilen işin kaydı maddeyi günlerce tuttu).
            if run.get("status") in ("kuyrukta", "calisiyor") and self._run_alive(int(run["id"])):
                held[item["project_id"]] = held.get(item["project_id"], 0) + 1
                continue
            by_project.setdefault(item["project_id"], []).append(item)
        started: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        for pid, count in held.items():
            if pid not in by_project:
                skipped.append({"project_id": pid, "project_name": self.svc.projects.get(pid)["name"],
                                "items": count, "run_id": None, "sessions": 0,
                                "text_tr": "Bu projede bir Claude takvim oturumu zaten sürüyor ya da sırada;"
                                           " bitince yeniden başlatın"})
        for pid, items in by_project.items():
            project = self.svc.projects.get(pid)
            res = self._start_calendar_project(project, items, actor=actor, agent_id=agent_id, user_id=user_id)
            entry = {"project_id": pid, "project_name": project["name"], "items": len(items),
                     "run_id": res["run_id"], "sessions": res.get("sessions", 0)}
            if res["skipped_tr"]:
                skipped.append({**entry, "text_tr": res["skipped_tr"]})
            else:
                started.append(entry)
        for pid, count in panel_off.items():
            same = next((e for e in skipped if e["project_id"] == pid), None)
            if same:  # proje başına tek satır: iki gerekçe birlikte yazılır
                same.update(items=same["items"] + count, text_tr=f"{same['text_tr']} · {PANEL_OFF_TR}")
            else:
                skipped.append({"project_id": pid, "project_name": self.svc.projects.get(pid)["name"],
                                "items": count, "run_id": None, "sessions": 0, "text_tr": PANEL_OFF_TR})
        started.sort(key=lambda e: e["project_name"])
        skipped.sort(key=lambda e: e["project_name"] or "")
        what = "\"Sizin işiniz\" takvim maddeleri yeniden denendi" if waiting else "Zamanı gelen tüm takvim görevleri"
        self.svc.audit.record("claude.calendar.run_all", f"{what}: {len(started)} proje"
                              f" başlatıldı, {len(skipped)} atlandı", actor_type="user", actor=actor, risk="B",
                              details={"waiting": waiting, "started": [e["project_id"] for e in started],
                                       "skipped": [[e["project_id"], e["text_tr"]] for e in skipped]})
        return {"started": started, "skipped": skipped}

    def _start_calendar_project(self, project: dict[str, Any], items: list[dict[str, Any]], *, actor: str,
                                agent_id: int | None, user_id: int | None = None) -> dict[str, Any]:
        """Faz 77: maddeler `CALENDAR_CHUNK`'lık oturumlara bölünür; oturumlar `claude-calendar` ortak kaynağı
        yüzünden sırayla açılır. Dönüş: ilk çalışmanın kimliği ve oturum sayısı."""
        found = (self._agent_target(project, agent_id, user_id=user_id) if self.svc.cfg.server
                 else self._local_target(project))
        if "skipped_tr" in found:
            return found
        chunks = [items[i:i + CALENDAR_CHUNK] for i in range(0, len(items), CALENDAR_CHUNK)]
        first: int | None = None
        for n, part in enumerate(chunks, 1):
            prompt = build_calendar_prompt(project["name"], part, site=project.get("primary_domain"))
            # Faz 97: panel işi (web paneli) de web araçlı profilde açılır; tıklama izin listesinde değildir,
            # auto izin kipinde her tıklamaya Claude'un güvenlik sınıflandırıcısı karar verir.
            profile = "check" if any(i["mode"] in ("kontrol", "panel") for i in part) else "fix"
            title = "Takvim görevi" if len(part) == 1 else f"{len(part)} takvim görevi"
            if len(chunks) > 1:
                title += f" ({n}/{len(chunks)})"
            # İlk oturum projenin olağan kuyruk anahtarını kullanır; sonrakiler aynı anahtarla ilkine bağlanıp hiç
            # çalışmadan kalmasın diye kendi anahtarını alır ("projede tek etkin çalıştırma" ilk oturumla korunur).
            res = self._queue_run(project, [], prompt, repo_path=found["repo_path"], branch=found["branch"],
                                  actor=actor, payload=found["payload"], title_tr=f"{project['name']}: {title}",
                                  kind="calendar", calendar_item_ids=[int(i["id"]) for i in part],
                                  tool_profile=profile, job_kind="claude.calendar_run",
                                  dedupe_key=None if n == 1 else
                                  f"claude.fix:{project['id']}:takvim:{secrets.token_hex(4)}")
            first = first if first is not None else res["run_id"]
        return {"run_id": first, "skipped_tr": None, "sessions": len(chunks)}

    # ==== Faz 98: zamanı gelen takvim görevlerini her gün kendiliğinden başlat ===================================
    def calendar_auto(self) -> dict[str, Any]:
        s = self.svc.settings
        sched = self.db.one("SELECT next_run_at, last_run_at FROM schedules WHERE key='calendar.auto_run'") or {}
        uid = int(s.get("calendar.auto_run_user_id") or 0)
        who = self.db.scalar("SELECT display_name FROM users WHERE id=?", (uid,)) if uid else None
        return {"enabled": bool(s.get("calendar.auto_run")), "at": str(s.get("calendar.auto_run_at")),
                "user_id": uid or None, "user_name": who, "next_run_at": sched.get("next_run_at"),
                "last_run_at": sched.get("last_run_at")}

    def set_calendar_auto(self, *, enabled: bool | None = None, at: str | None = None,
                          actor: str = "kullanici") -> dict[str, Any]:
        """Kullanıcı takvim sayfasından açar/kapatır. Sunucuda Claude oturumları açan kişinin ajanında açılır
        (Büyüme Deneyleri otomatik pilotu gibi); kişi belirlenemezse açılmaz."""
        changes: dict[str, Any] = {}
        if at is not None:
            changes["calendar.auto_run_at"] = at
        if enabled is not None:
            changes["calendar.auto_run"] = bool(enabled)
            if enabled and self.svc.cfg.server:
                uid = user_id_of(self.svc, actor_name())
                if uid is None:
                    raise ClaudeFixError("Otomatik görevleri açan kişi belirlenemedi; oturum açarak yeniden deneyin")
                changes["calendar.auto_run_user_id"] = uid
        try:
            self.svc.settings.update(changes)
        except SettingsError as exc:
            raise ClaudeFixError(str(exc)) from exc
        self.svc.scheduler.ensure_defaults()
        cur = self.calendar_auto()
        self.svc.audit.record("calendar.auto_run", "Kontrol Takvimi otomatik görevler: "
                              f"{'açık' if cur['enabled'] else 'kapalı'} ({cur['at']})", actor_type="user",
                              actor=actor, risk="B", details={"enabled": cur["enabled"], "at": cur["at"]})
        return cur

    # ==== Faz 64: Kontrol Kuyruğu'nda "Claude'a incelet" =========================================================
    def start_inspect(self, project_id: int, items: list[dict[str, Any]], *, actor: str = "kullanici",
                      agent_id: int | None = None) -> dict[str, Any]:
        """Kuyruktaki sayfaları (aynı projenin) tek Claude oturumunda incelettirir. Claude dosya değiştiremez (araç
        profili "inspect"); sonucu `[SONUÇ]` satırlarıyla yazar, iş bitince `svc.review.apply_claude_run` satırları
        kuyruğun hücrelerine işler. Kill switch, "projede tek etkin çalıştırma" ve sunucuda kişinin kendi ajanı
        kuralları takvimdekiyle aynıdır."""
        if not self.svc.claude.automation_enabled():
            return {"run_id": None, "skipped_tr": "Claude otomasyonu durduruldu (kill switch açık)"}
        if not items:
            return {"run_id": None, "skipped_tr": "İncelenecek sayfa yok"}
        if not access.can_see(self.db, project_id):
            raise ClaudeFixError("Proje bulunamadı ya da bu projenin üyesi değilsiniz")
        project = self.svc.projects.get(project_id)
        found = self._agent_target(project, agent_id) if self.svc.cfg.server else self._local_target(project)
        if "skipped_tr" in found:
            return found
        cfg = self.svc.uitest.get_config(project_id)
        prompt = build_inspect_prompt(project["name"], items, site=project.get("primary_domain"),
                                      dark_mode_method=cfg["dark_mode_method"],
                                      dark_mode_selector=cfg.get("dark_mode_selector"))
        title = "Sayfa incelemesi" if len(items) == 1 else f"{len(items)} sayfa incelemesi"
        return self._queue_run(project, [], prompt, repo_path=found["repo_path"], branch=found["branch"],
                               actor=actor, payload=found["payload"], title_tr=f"{project['name']}: {title}",
                               kind="inspect", review_item_ids=[int(i["id"]) for i in items],
                               tool_profile="inspect", job_kind="claude.inspect_run")

    # ==== Faz 69: Gündem Radarı'nda "Makale yazdır" =============================================================
    def start_radar_article(self, project_id: int, topic: dict[str, Any], match: dict[str, Any], *,
                            adapter: str | None, actor: str = "kullanici",
                            agent_id: int | None = None) -> dict[str, Any]:
        """Konu için projenin blog biçiminde taslak yazdırır (ya da mevcut yazıyı günceller). Araç profili "check":
        dosya düzenleme + kaynakları doğrulamak için WebFetch/WebSearch. Yayına alma Blog Merkezi'nde kullanıcının
        onayıyla yapılır; commit/push yasağı ve "projede tek etkin çalıştırma" kuralı diğer oturumlarla aynıdır."""
        if not self.svc.claude.automation_enabled():
            return {"run_id": None, "skipped_tr": "Claude otomasyonu durduruldu (kill switch açık)"}
        if not access.can_see(self.db, project_id):
            raise ClaudeFixError("Proje bulunamadı ya da bu projenin üyesi değilsiniz")
        project = self.svc.projects.get(project_id)
        found = self._agent_target(project, agent_id) if self.svc.cfg.server else self._local_target(project)
        if "skipped_tr" in found:
            return found
        prompt = build_article_prompt(project["name"], topic, match, adapter=adapter,
                                      site=project.get("primary_domain"))
        return self._queue_run(project, [], prompt, repo_path=found["repo_path"], branch=found["branch"],
                               actor=actor, payload=found["payload"], title_tr=f"{project['name']}: Makale yazımı",
                               kind="article", tool_profile="check", job_kind="claude.article_run")

    # ==== Faz 80: Büyüme Deneyleri ==============================================================================
    def start_growth(self, project_id: int, prompt: str, *, actor: str = "kullanici", agent_id: int | None = None,
                     user_id: int | None = None, title_tr: str) -> dict[str, Any]:
        """Tek blog yazısında deney değişikliği (ya da geri alması). Araç profili "fix"; otomatik kip, kirli kopyada
        da çalışır. `user_id`: sunucuda otomatik pilotun oturumu açan kişinin ajanında açılması için."""
        if not self.svc.claude.automation_enabled():
            return {"run_id": None, "skipped_tr": "Claude otomasyonu durduruldu (kill switch açık)"}
        if not access.can_see(self.db, project_id):
            raise ClaudeFixError("Proje bulunamadı ya da bu projenin üyesi değilsiniz")
        project = self.svc.projects.get(project_id)
        found = (self._agent_target(project, agent_id, user_id=user_id) if self.svc.cfg.server
                 else self._local_target(project))
        if "skipped_tr" in found:
            return found
        return self._queue_run(project, [], prompt, repo_path=found["repo_path"], branch=found["branch"],
                               actor=actor, payload=found["payload"], title_tr=title_tr, kind="growth",
                               tool_profile="fix", job_kind="claude.growth_run")

    def _local_target(self, project: dict[str, Any]) -> dict[str, Any]:
        import shutil as _shutil

        if not _shutil.which("claude"):
            return {"run_id": None, "skipped_tr": "Claude CLI bu bilgisayarda kurulu değil (PATH'te yok)"}
        repo_path = self.svc.localrepo.repo_path(project["id"])
        if repo_path is None:
            return {"run_id": None,
                    "skipped_tr": "Projenin bilgisayardaki klasör yolu tanımlı değil (Yayın Merkezi'nden ekleyin)"}
        if not (repo_path / ".git").exists():
            return {"run_id": None, "skipped_tr": f"Klasör bir git deposu değil: {repo_path}"}
        code, branch, _ = _git(repo_path, ["rev-parse", "--abbrev-ref", "HEAD"])
        if code != 0:
            return {"run_id": None, "skipped_tr": "Dal bilgisi okunamadı"}
        if branch not in MAIN_BRANCHES:
            return {"run_id": None, "skipped_tr": f"Ana dalda değil (şu an: {branch}) — DevKubbe başka dala geçmez"}
        active = self._active_run_or_heal(project["id"])
        if active is not None:
            return {"run_id": active, "skipped_tr": f"Bu proje için zaten bir Claude çalışması sürüyor (#{active});"
                                                    f" bitmesini bekleyin"}
        return {"repo_path": str(repo_path), "branch": branch, "payload": {}}

    def _agent_target(self, project: dict[str, Any], agent_id: int | None, *,
                      user_id: int | None = None) -> dict[str, Any]:
        user_id = user_id if user_id is not None else user_id_of(self.svc, actor_name())
        if user_id is None:
            return {"run_id": None, "skipped_tr": "Claude'un hangi kişinin bilgisayarında çalışacağı bilinmiyor"}
        if agent_id is not None and self.db.scalar("SELECT user_id FROM agents WHERE id=? AND revoked_at IS NULL",
                                                   (agent_id,)) != user_id:
            return {"run_id": None, "skipped_tr": "Seçilen ajan sizin bilgisayarınız değil"}
        needs = (caps.CLAUDE, caps.repo_cap(project["slug"]))
        if not self.svc.hub.can_serve(needs, user_id=user_id, agent_id=agent_id):
            return {"run_id": None, "skipped_tr": self.svc.hub.missing_tr(needs, user_id=user_id, agent_id=agent_id)
                    + ". Ayarlar → Yerel ajan'dan bu bilgisayarı bağlayın, Yayın Merkezi'nden projenin klasörünü"
                      " tanıtın; Claude CLI kurulu olmalı."}
        active = self._active_run_or_heal(project["id"])
        if active is not None:
            return {"run_id": active, "skipped_tr": f"Bu proje için zaten bir Claude çalışması sürüyor (#{active});"
                                                    f" bitmesini bekleyin"}
        return {"repo_path": f"ajan:{project['slug']}", "branch": None,
                "payload": {"user_id": user_id, "agent_id": agent_id}}

    def _queue_run(self, project: dict[str, Any], task_ids: list[int], prompt: str, *, repo_path: str,
                   branch: str | None, actor: str, payload: dict[str, Any], title_tr: str,
                   kind: str = "tasks", app_id: int | None = None, deployment_uuid: str | None = None,
                   calendar_item_ids: list[int] | None = None, tool_profile: str = "fix",
                   job_kind: str = "claude.fix_run", review_item_ids: list[int] | None = None,
                   dedupe_key: str | None = None) -> dict[str, Any]:
        project_id = int(project["id"])
        prompt = prompt_language(self.svc.settings.get("app.language")) + prompt
        now = now_iso()
        cal_ids = calendar_item_ids or []
        rev_ids = review_item_ids or []
        with self.db.tx() as c:
            cur = c.execute(
                "INSERT INTO claude_fix_runs(project_id, status, task_ids_json, prompt_tr, repo_path, branch,"
                " created_at, started_by, kind, app_id, deployment_uuid, calendar_item_id, calendar_item_ids_json,"
                " tool_profile, review_item_ids_json) VALUES (?, 'kuyrukta', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (project_id, json.dumps(task_ids), prompt, repo_path, branch, now, resolve_actor(actor), kind,
                 app_id, deployment_uuid, cal_ids[0] if cal_ids else None, json.dumps(cal_ids), tool_profile,
                 json.dumps(rev_ids)))
            run_id = int(cur.lastrowid)
        job_id, _created = self.svc.queue.enqueue(
            job_kind, project_id=project_id, payload={"run_id": run_id, **payload},
            dedupe_key=dedupe_key or f"claude.fix:{project_id}", title_tr=title_tr)
        with self.db.tx() as c:
            c.execute("UPDATE claude_fix_runs SET job_id=? WHERE id=?", (job_id, run_id))
        self.svc.audit.record("claude.fix.start", f"{title_tr} kuyruğa alındı ({len(task_ids)} görev)",
                              actor_type="user", actor=actor, project_id=project_id,
                              entity_type="claude_fix_run", entity_id=run_id, risk="B",
                              details={"task_ids": task_ids, "job_id": job_id, "kind": kind,
                                       "calendar_item_ids": cal_ids, "review_item_ids": rev_ids,
                                       "tool_profile": tool_profile})
        return {"run_id": run_id, "skipped_tr": None}

    def _run_alive(self, run_id: int) -> bool:
        """Faz 77: `kuyrukta`/`çalışıyor` görünen çalışmanın işi gerçekten kuyrukta ya da sürüyor mu? İşi iptal
        edilmiş/bitmiş kayıt kapatılır (kural 6: görünüşe değil gerçek duruma bakılır)."""
        row = self.db.one("SELECT id, job_id, status FROM claude_fix_runs WHERE id=?", (run_id,))
        if row is None or row["status"] not in ("kuyrukta", "calisiyor"):
            return False
        job_status = self.db.scalar("SELECT status FROM jobs WHERE id=?", (row["job_id"],)) if row["job_id"] else None
        if job_status in ("queued", "running", "retrying"):
            return True
        with self.db.tx() as c:
            c.execute("UPDATE claude_fix_runs SET status='iptal', error_tr=?, finished_at=? WHERE id=?",
                      ("Bu çalışmanın işi kuyruktan kalktı (iptal edildi ya da yarıda kaldı); kayıt kapatıldı.",
                       now_iso(), run_id))
        self._after_heal(run_id)
        return False

    def _after_heal(self, run_id: int) -> None:
        """Kendiliğinden "iptal"e çekilen çalışmanın sahibine haber verilir: büyüme deneyi "hazırlanıyor"da
        kalmasın (Faz 80)."""
        if self.db.scalar("SELECT kind FROM claude_fix_runs WHERE id=?", (run_id,)) != "growth":
            return
        try:
            self.svc.growth.run_finished(run_id)
        except Exception:
            log.warning("Büyüme deneyi durumu güncellenemedi: çalışma #%s", run_id, exc_info=True)

    def _active_run_or_heal(self, project_id: int) -> int | None:
        """`kuyrukta`/`çalışıyor` görünen son çalışmayı döner — ama önce gerçekten canlı bir işe bağlı mı
        diye `jobs` tablosundan doğrular. `dedupe_key` proje başına tek iş kuyrukladığı için, bir çalışma
        hâlâ 'kuyrukta' görünürken işi zaten bitmişse (örn. art arda tıklamada aynı işe denk gelip hiç
        kendi işini alamamışsa) bu satır sonsuza dek 'kuyrukta' kalır; burada 'iptal' olarak düzeltilip
        yeni bir çalışmanın başlamasına izin verilir (kural 6: sessizce 'uygun' sayılmaz, gerçek duruma
        bakılır)."""
        row = self.db.one(
            "SELECT id, job_id FROM claude_fix_runs WHERE project_id=? AND status IN ('kuyrukta','calisiyor')"
            " ORDER BY id DESC LIMIT 1", (project_id,))
        if row is None:
            return None
        job_status = self.db.scalar("SELECT status FROM jobs WHERE id=?", (row["job_id"],)) if row["job_id"] else None
        if job_status in ("queued", "running", "retrying"):
            return int(row["id"])
        with self.db.tx() as c:
            c.execute("UPDATE claude_fix_runs SET status='iptal', error_tr=?, finished_at=? WHERE id=?",
                      ("Bu çalışma hiç işlenmedi (aynı projede art arda tetiklenen başka bir çalışmayla"
                       " aynı kuyruk yuvasını paylaştı); yeniden deneyin.", now_iso(), row["id"]))
        self._after_heal(int(row["id"]))
        return None

    def _open_tasks(self, project_id: int, *, with_urls_only: bool = True) -> list[dict[str, Any]]:
        """`with_urls_only`: nedeninin Search Console'dan okunmuş en az bir örnek adresi olmayan görev Claude'a
        gönderilmez — "Adresler (0 adet)" ile giden görevde Claude'un düzeltebileceği bir şey yok (2026-10-20,
        bir sitede örnek adresleri okunamamış üç neden boş listeyle Claude'a gitti)."""
        open_statuses = task_model.OPEN_STATUSES
        url_filter = (" AND EXISTS (SELECT 1 FROM gsc_index_reasons r JOIN gsc_index_reason_urls u"
                      " ON u.reason_id=r.id WHERE r.project_id=tasks.project_id AND u.present=1"
                      " AND tasks.cluster_key='gsc.reason:' || r.project_id || ':' || r.reason_key)"
                      if with_urls_only else "")
        return self.db.query(
            "SELECT id, title_tr, description_tr FROM tasks WHERE project_id=? AND action_channel='code_change'"  # noqa: S608
            f" AND cluster_key LIKE ? AND status IN ({','.join('?' * len(open_statuses))}){url_filter} ORDER BY id",
            (project_id, f"gsc.reason:{project_id}:%", *open_statuses))

    # ==== iş ===================================================================================================
    def run_job(self, run_id: int, ctx: JobContext | None = None) -> dict[str, Any]:
        run = self._load_run(run_id)
        task_ids: list[int] = json.loads(run["task_ids_json"])
        timeout_s = int(self.svc.settings.get("claude.fix_timeout_minutes")) * 60
        if run.get("kind") == "calendar":
            n_items = len(json.loads(run.get("calendar_item_ids_json") or "[]")) or 1
            timeout_s = max(timeout_s, n_items * CALENDAR_ITEM_MINUTES * 60)
        if self.svc.cfg.server:
            try:
                local = self._run_on_agent(run, task_ids, ctx, timeout_s)
            except AgentCallCancelled:
                local = {"status": "iptal", "error_tr": "Kullanıcı iptal etti"}
            except AgentUnavailable:
                raise  # işçi işi "ajan bekleniyor" olarak kuyruğa döndürür; çalışma kuyrukta kalır
            except AgentCallError as exc:
                local = {"status": "hata", "error_tr": f"Ajan: {exc}"}
        else:
            self._mark_running(run_id, task_ids)
            check_cancel = (lambda: ctx.cancelled()) if ctx is not None else (lambda: False)
            local = execute_local(self.runner, Path(run["repo_path"]), run["prompt_tr"], timeout_s=timeout_s,
                                  check_cancel=check_cancel, profile=run.get("tool_profile") or "fix",
                                  auto=run.get("kind") in _AUTO_KINDS, dirty_ok=run.get("kind") in _DIRTY_OK_KINDS)
        out = self._apply(run_id, run, task_ids, local)
        if run.get("kind") == "inspect":
            # Faz 64: Claude'un [SONUÇ] satırları kuyruğun hücrelerine işlenir; bitmeyen çalışma kayda not düşer.
            try:
                self.svc.review.apply_claude_run(run_id)
            except Exception:
                log.warning("Kontrol kuyruğuna Claude sonucu işlenemedi: çalışma #%s", run_id, exc_info=True)
        if run.get("kind") == "article":
            # Faz 69: Gündem Radarı'ndaki konu "taslak hazır" olur (dosya değişmediyse önceki karara döner).
            try:
                self.svc.radar.article_finished(run_id)
            except Exception:
                log.warning("Gündem Radarı makale durumu güncellenemedi: çalışma #%s", run_id, exc_info=True)
        if run.get("kind") == "growth":
            # Faz 80: Büyüme deneyi "inceleme bekliyor"a geçer (ya da değişiklik yoksa iptal olur).
            try:
                self.svc.growth.run_finished(run_id)
            except Exception:
                log.warning("Büyüme deneyi durumu güncellenemedi: çalışma #%s", run_id, exc_info=True)
        if run.get("kind") == "calendar":
            # Faz 77: Claude'un [SONUÇ] satırları maddelere işlenir ("yapıldı" push beklemeden kapanır, bitmeyen
            # madde sonraki deneme gününe kayar). Ardından dosya yeniden okunur (sunucuda push sonrası görünür).
            try:
                self.svc.agenda.apply_claude_run(run_id)
            except Exception:
                log.warning("Takvim: Claude sonucu maddelere işlenemedi: çalışma #%s", run_id, exc_info=True)
            try:
                self.svc.agenda.resync_project(int(run["project_id"]))
            except Exception:
                log.warning("Takvim yeniden okunamadı: proje #%s", run["project_id"], exc_info=True)
        return out

    def _mark_running(self, run_id: int, task_ids: list[int]) -> None:
        with self.db.tx() as c:
            c.execute("UPDATE claude_fix_runs SET status='calisiyor', started_at=? WHERE id=?", (now_iso(), run_id))
        for tid in task_ids:
            self._advance_to_in_progress(tid)

    def _run_on_agent(self, run: dict[str, Any], task_ids: list[int], ctx: JobContext | None,
                      timeout_s: int) -> dict[str, Any]:
        """Faz 44: Claude, işi başlatan kişinin bilgisayarındaki ajanda çalışır; sonuç burada uygulanır."""
        project = self.svc.projects.get(run["project_id"])
        payload = ctx.payload if ctx is not None else {}

        def claimed(info: dict[str, Any]) -> None:
            label = f"{info.get('name') or 'ajan'} ({info.get('username') or '?'})"
            with self.db.tx() as c:
                c.execute("UPDATE claude_fix_runs SET agent_id=?, agent_name=? WHERE id=?",
                          (info["agent_id"], label, run["id"]))
            self._mark_running(int(run["id"]), task_ids)

        def on_event(evt: dict[str, Any]) -> None:
            if ctx is not None and evt.get("type") == "progress":
                ctx.progress(evt.get("progress"), evt.get("text"), force=True)

        action_tr = _ACTION_TR.get(run.get("kind") or "tasks", "Claude ile düzeltme")
        title_tr = f"{project['name']}: {action_tr}"
        return self.svc.hub.call(
            "claude.fix", {"slug": project["slug"], "prompt": run["prompt_tr"], "timeout_s": timeout_s,
                           "profile": run.get("tool_profile") or "fix", "auto": run.get("kind") in _AUTO_KINDS,
                           "dirty_ok": run.get("kind") in _DIRTY_OK_KINDS},
            needs=(caps.CLAUDE, caps.repo_cap(project["slug"])), user_id=payload.get("user_id"),
            agent_id=payload.get("agent_id"), title_tr=title_tr,
            job_id=ctx.job_id if ctx is not None else None, timeout=timeout_s + 600, on_event=on_event,
            check_cancel=(lambda: ctx.cancelled()) if ctx is not None else None, on_claimed=claimed)

    def _apply(self, run_id: int, run: dict[str, Any], task_ids: list[int], local: dict[str, Any]) -> dict[str, Any]:
        """Çalıştırmanın (bu bilgisayarda ya da ajanda) sonucunu kaydeder; görevleri ve bildirimi günceller."""
        status = local.get("status")
        if status == "iptal":
            self._finish(run_id, status="iptal", error_tr=local.get("error_tr") or "Kullanıcı iptal etti",
                         task_ids=task_ids, task_status="planned")
            return {"status": "iptal"}
        if status != "tamam":
            error_tr = str(local.get("error_tr") or "Bilinmeyen hata")
            # Ön koşul hatası (kirli çalışma kopyası, pull başarısız…): görev başarısız sayılmaz, plana döner.
            self._finish(run_id, status="hata", error_tr=error_tr, task_ids=task_ids,
                         task_status="planned" if local.get("precheck") else "failed")
            return {"status": "hata", "error_tr": error_tr}
        result = local.get("result") or {}
        changed_files = local.get("changed_files") or []
        warnings = local.get("warnings") or []
        is_error = bool(result.get("is_error"))
        # Etkileşimli terminal oturumunda (gerçek CliClaudeRunner) JSON sonuç yok; kullanıcı pencerede
        # gördüğü için PCC'de genel bir not yeter.
        result_tr = result.get("result_tr") or "Terminal oturumu kapandı; değişiklikleri aşağıda inceleyin."
        # Hiç dosya değişmediyse (gerçek olayda görüldü: Claude kodda bir şey yapamayınca da is_error=False
        # dönüyor) görevi "done" saymak kural 6'yı ihlal eder — hiçbir kanıt yok. "no_changes" ayrı ele
        # alınır: görev ne tamamlandı ne de PCC'nin anladığı anlamda "hata" (oturum çökmedi), insan karar
        # vermeli.
        no_changes = not is_error and not changed_files
        inspect = run.get("kind") == "inspect"
        # İnceleme kirli kopyada da çalışır: oturumdan önce zaten değişmiş dosyalar (başka oturumların işi)
        # incelemenin değişikliği sayılmaz.
        inspect_changed = [f for f in changed_files if not f.get("was_dirty_before")] if inspect else []
        if inspect_changed:
            # İnceleme profilinde dosya düzenleme aracı yok; yine de değişiklik görüldüyse gizlenmez.
            warnings = [*warnings, "İnceleme oturumu dosya değiştirdi (beklenmiyordu); değişiklikleri inceleyin"]
        now = now_iso()
        with self.db.tx() as c:
            c.execute(
                "UPDATE claude_fix_runs SET status=?, branch=coalesce(?, branch), dirty_before_json=?,"
                " head_before=?, head_after=?, changed_files_json=?, diff_text=?, warnings_json=?, result_tr=?,"
                " error_tr=?, session_id=?, cost_usd=?, duration_ms=?, started_at=coalesce(started_at, ?),"
                " finished_at=? WHERE id=?",
                ("hata" if is_error else "tamam", local.get("branch"), json.dumps(local.get("dirty_before") or []),
                 local.get("head_before"), local.get("head_after"), json.dumps(changed_files),
                 str(local.get("diff") or "")[:MAX_DIFF_CHARS], json.dumps(warnings), result_tr,
                 result_tr if is_error else None, result.get("session_id"), result.get("cost_usd"),
                 result.get("duration_ms"), now, now, run_id))
        if no_changes:
            task_note = ("Claude oturumu hiçbir dosyayı değiştirmeden bitti; görev çözülmüş sayılamaz."
                        " Terminaldeki son mesajı kontrol edip görevi elle kapatın ya da yeniden deneyin.")
        else:
            task_note = result_tr
        for tid in task_ids:
            self._transition_safe(tid, "failed" if (is_error or no_changes) else "done", note_tr=task_note)
        project = self.svc.projects.get(run["project_id"])
        if inspect:
            # Faz 64: inceleme dosya değiştirmez; "hiçbir dosya değiştirmeden bitti" burada beklenen sonuçtur.
            notif_kind = "claude.fix_failed" if is_error else (
                "claude.inspect_changed" if inspect_changed else "claude.inspect_done")
            label = "başarısız" if is_error else ("dosya değiştirdi, inceleyin" if inspect_changed
                                                  else "bitti, sonuçlar Kontrol Kuyruğu'nda")
        else:
            notif_kind = "claude.fix_failed" if is_error else (
                "claude.fix_no_changes" if no_changes else "claude.fix_done")
            label = "başarısız" if is_error else ("hiçbir dosya değiştirmeden bitti" if no_changes
                                                  else "tamam, incelemenizi bekliyor")
        subject = _SUBJECT_TR.get(run.get("kind") or "tasks", "Claude düzeltmesi")
        self.svc.notifications.create(
            notif_kind, f"{project['name']}: {subject} {label}",
            severity="error" if is_error else ("warning" if no_changes else "success"), project_id=run["project_id"],
            entity_type="claude_fix_run", entity_id=run_id, dedupe_key=f"{notif_kind}:{run_id}")
        agent_name = self.db.scalar("SELECT agent_name FROM claude_fix_runs WHERE id=?", (run_id,))
        self.svc.audit.record("claude.fix.finish", f"{project['name']}: Claude düzeltmesi bitti"
                              f" ({'hata' if is_error else 'tamam'})", actor_type="system", actor="claude-duzeltme",
                              project_id=run["project_id"], entity_type="claude_fix_run", entity_id=run_id, risk="B",
                              details={"changed_files": len(changed_files), "warnings": warnings,
                                       "agent": agent_name})
        return {"status": "hata" if is_error else "tamam"}

    def _finish(self, run_id: int, *, status: str, error_tr: str, task_ids: list[int], task_status: str) -> None:
        with self.db.tx() as c:
            c.execute("UPDATE claude_fix_runs SET status=?, error_tr=?, finished_at=? WHERE id=?",
                      (status, error_tr, now_iso(), run_id))
        for tid in task_ids:
            self._transition_safe(tid, task_status, note_tr=error_tr)
        run = self._load_run(run_id)
        self.svc.audit.record("claude.fix.finish", f"Claude düzeltmesi: {status}", actor_type="system",
                              actor="claude-duzeltme", project_id=run["project_id"], entity_type="claude_fix_run",
                              entity_id=run_id, risk="B", details={"error": error_tr})

    def _advance_to_in_progress(self, task_id: int) -> None:
        row = self.db.one("SELECT status FROM tasks WHERE id=?", (task_id,))
        if row is None:
            return
        order = (task_model.NEW, task_model.REVIEWED, task_model.PLANNED, task_model.IN_PROGRESS)
        if row["status"] not in order:
            return
        for target in order[order.index(row["status"]) + 1:]:
            self._transition_safe(task_id, target)

    def _transition_safe(self, task_id: int, to_status: str, *, note_tr: str | None = None) -> None:
        try:
            self.svc.tasks.transition(task_id, to_status, note_tr=note_tr, actor="claude-duzeltme",
                                      actor_type="system")
        except Exception:
            log.warning("Görev geçişi atlandı: #%s -> %s", task_id, to_status, exc_info=True)

    def _load_run(self, run_id: int) -> dict[str, Any]:
        row = self.db.one("SELECT * FROM claude_fix_runs WHERE id=?", (run_id,))
        if row is None or not access.can_see(self.db, row["project_id"]):
            raise ClaudeFixError(f"Çalışma bulunamadı: {run_id}")
        return row

    # ==== liste / ayrıntı ======================================================================================
    def list_runs(self, project_id: int) -> list[dict[str, Any]]:
        rows = self.db.query("SELECT id, status, review_state, result_tr, error_tr, created_at, started_at,"
                             " finished_at, cost_usd, agent_id, agent_name, started_by, kind, app_id,"
                             " calendar_item_id, calendar_item_ids_json, tool_profile, review_item_ids_json"
                             " FROM claude_fix_runs WHERE project_id=?"
                             " ORDER BY id DESC LIMIT 50", (project_id,))
        for r in rows:
            r["calendar_item_ids"] = json.loads(r.pop("calendar_item_ids_json") or "[]")
            r["review_item_ids"] = json.loads(r.pop("review_item_ids_json") or "[]")
        return rows

    def get_run(self, run_id: int) -> dict[str, Any]:
        row = self._load_run(run_id)
        row["task_ids"] = json.loads(row.pop("task_ids_json"))
        row["dirty_before"] = json.loads(row.pop("dirty_before_json"))
        row["changed_files"] = json.loads(row.pop("changed_files_json"))
        row["warnings"] = json.loads(row.pop("warnings_json"))
        row["calendar_item_ids"] = json.loads(row.pop("calendar_item_ids_json") or "[]")
        row["review_item_ids"] = json.loads(row.pop("review_item_ids_json") or "[]")
        return row

    # ==== inceleme =============================================================================================
    def review(self, run_id: int, approve: bool, *, note_tr: str | None = None,
              actor: str = "kullanici") -> dict[str, Any]:
        run = self._load_run(run_id)
        if run["status"] != "tamam":
            raise ClaudeFixError("Bu çalışma henüz tamamlanmadı ya da hatalı bitti")
        if run["review_state"] != "bekliyor":
            raise ClaudeFixError(f"Bu çalışma zaten karara bağlanmış: {run['review_state']}")
        now = now_iso()
        with self.db.tx() as c:
            c.execute("UPDATE claude_fix_runs SET review_state=?, reviewed_by=?, reviewed_at=?, note_tr=?"
                      " WHERE id=?",
                      ("onaylandi" if approve else "reddedildi", resolve_actor(actor), now, note_tr, run_id))
        if not approve:
            for tid in json.loads(run["task_ids_json"]):
                self._transition_safe(tid, "failed",
                                     note_tr=note_tr or "Claude düzeltmesi reddedildi (incelemede)")
        self.svc.audit.record("claude.fix.review", f"Claude düzeltmesi {'onaylandı' if approve else 'reddedildi'}",
                              actor_type="user", actor=actor, project_id=run["project_id"],
                              entity_type="claude_fix_run", entity_id=run_id, risk="B", details={"note": note_tr})
        return self.get_run(run_id)

    def revert(self, run_id: int, *, confirm: bool, actor: str = "kullanici") -> dict[str, Any]:
        if not confirm:
            raise ClaudeFixError("Geri alma için onay gerekli")
        run = self._load_run(run_id)
        if run["status"] != "tamam":
            raise ClaudeFixError("Bu çalışma tamamlanmadı, geri alınacak değişiklik yok")
        if run["review_state"] == "geri_alindi":
            raise ClaudeFixError("Bu çalışma zaten geri alındı")
        dirty_before = set(json.loads(run["dirty_before_json"]))
        changed = json.loads(run["changed_files_json"])
        to_revert = [f["path"] for f in changed if f["path"] not in dirty_before]
        skipped = [f["path"] for f in changed if f["path"] in dirty_before]
        patch_dir = self.svc.paths.data / "claude-runs"
        patch_dir.mkdir(parents=True, exist_ok=True)
        if self.svc.cfg.server:
            out = self._revert_on_agent(run, to_revert)
            if out.get("patch"):
                (patch_dir / f"{run_id}.patch").write_text(str(out["patch"]), encoding="utf-8")
            reverted = [str(x) for x in out.get("reverted") or []]
            skipped += [str(x) for x in out.get("skipped") or []]
        else:
            reverted, more = revert_local(Path(run["repo_path"]), to_revert, patch_dir / f"{run_id}.patch")
            skipped += more
        now = now_iso()
        with self.db.tx() as c:
            c.execute("UPDATE claude_fix_runs SET review_state='geri_alindi', reviewed_by=?, reviewed_at=?"
                      " WHERE id=?", (resolve_actor(actor), now, run_id))
        for tid in json.loads(run["task_ids_json"]):
            self._transition_safe(tid, "failed", note_tr="Claude'un değişiklikleri DevKubbe'den geri alındı")
        self.svc.audit.record("claude.fix.revert", f"Claude düzeltmesi geri alındı ({len(reverted)} dosya)",
                              actor_type="user", actor=actor, project_id=run["project_id"],
                              entity_type="claude_fix_run", entity_id=run_id, risk="B",
                              details={"reverted": reverted, "skipped": skipped, "agent": run.get("agent_name")})
        return {"reverted": reverted, "skipped": skipped}

    def _revert_on_agent(self, run: dict[str, Any], to_revert: list[str]) -> dict[str, Any]:
        """Dosyalar çalışmanın yapıldığı bilgisayarda: geri alma da o ajanda, yalnız o bilgisayarın sahibiyle."""
        if run["agent_id"] is None:
            raise ClaudeFixError("Bu çalışmanın yapıldığı bilgisayar bilinmiyor; geri alma o bilgisayarda elle"
                                 " yapılmalı")
        owner = self.db.scalar("SELECT user_id FROM agents WHERE id=?", (run["agent_id"],))
        me = current_user.get()
        if me is not None and owner != me.user_id:
            raise ClaudeFixError(f"Geri alma yalnız çalışmanın yapıldığı bilgisayarda ({run['agent_name']}), o"
                                 " bilgisayarın sahibi tarafından yapılabilir")
        slug = self.svc.projects.get(run["project_id"])["slug"]
        try:
            return self.svc.hub.call("claude.revert", {"slug": slug, "run_id": run["id"], "paths": to_revert},
                                     needs=(caps.repo_cap(slug),), agent_id=run["agent_id"],
                                     title_tr="Claude düzeltmesini geri al", timeout=180, claim_wait=20)
        except (AgentUnavailable, AgentCallError) as exc:
            raise ClaudeFixError(f"Geri alınamadı: {exc}") from exc


def calendar_auto_job(ctx: Any) -> dict[str, Any]:
    """Faz 98: zamanlanmış "Zamanı gelen tüm görevleri yap". Kapalıysa ya da Claude öldürme anahtarı açıksa hiçbir şey
    başlatmaz. "Senin işin" maddeleri (Claude'un kullanıcı dediği) gönderilmez; süren çalışması olan proje atlanır."""
    svc = ctx.svc
    if not svc.settings.get("calendar.auto_run"):
        return {"skipped": "kapalı"}
    uid = int(svc.settings.get("calendar.auto_run_user_id") or 0) or None
    ctx.progress(0.2, "Zamanı gelen takvim görevleri başlatılıyor", force=True)
    res = svc.claude_fix.start_calendar_all(actor=CALENDAR_AUTO_ACTOR, user_id=uid)
    started = sum(e["items"] for e in res["started"])
    if res["started"] or res["skipped"]:
        lines = [f"{e['project_name']}: {e['items']} madde" for e in res["started"]]
        lines += [f"{e['project_name'] or 'Genel'}: başlatılmadı — {e['text_tr']}" for e in res["skipped"]]
        svc.notifications.create(
            "calendar.auto_run",
            f"Kontrol Takvimi: {started} görev Claude'a verildi ({len(res['started'])} proje)" if res["started"]
            else "Kontrol Takvimi: otomatik görevler başlatılamadı",
            severity="info" if res["started"] else "warning", body_tr="\n".join(lines)[:2000],
            dedupe_key=f"calendar.auto_run:{now_iso()[:10]}:{'ok' if res['started'] else 'yok'}", dedupe_hours=20)
    return {"started": len(res["started"]), "items": started, "skipped": len(res["skipped"])}


# ==== yerel adımlar (masaüstünde ya da ajanda, bkz. agents/executor.py) ========================================
def execute_local(runner: Any, path: Path, prompt: str, *, timeout_s: int, check_cancel: Any,
                  team: bool = False, profile: str = "fix", auto: bool = False,
                  dirty_ok: bool = False) -> dict[str, Any]:
    """Claude'u çalışma kopyasında çalıştırır ve değişiklikleri çıkarır; veritabanına dokunmaz.
    `team`: ekip ajanında — çalışma kopyası ana dalda ve temiz olmalı, önce `git pull --ff-only` yapılır.
    `profile`: araç profili (`runner.tool_lists`; takvimin canlı kontrolü "check").
    `auto`: takvim — yeni oturum, auto izin kipi, iş bitince pencere kendiliğinden kapanır.
    `dirty_ok` (Faz 77, takvim): commit edilmemiş değişiklik varken de çalışır; pull yapılamazsa uyarıyla sürer.
    Takvim oturumu takvim.json'u değiştirdiği için sonraki toplu başlatma push edilene kadar hep reddediliyordu."""
    if not (path / ".git").exists():
        return {"status": "hata", "precheck": True, "error_tr": f"Klasör bir git deposu değil: {path}"}
    code, branch, _ = _git(path, ["rev-parse", "--abbrev-ref", "HEAD"])
    branch_name = branch if code == 0 else None
    if team and branch_name not in MAIN_BRANCHES:
        return {"status": "hata", "precheck": True,
                "error_tr": f"Ana dalda değil (şu an: {branch_name}) — DevKubbe başka dala geçmez"}
    # "inspect" (Claude'a incelet) dosyaya yazmaz ve canlı sayfaya bakar: temiz kopya ve pull gerekmez. Kullanıcının
    # klasörlerinde başka oturumların commit edilmemiş işi hep olduğundan bu şart incelemeyi hiç çalıştırmıyordu.
    pull_warnings: list[str] = []
    if team and profile != "inspect":
        code, status_out, _ = _git(path, ["status", "--porcelain=v1"])
        dirty = _porcelain_paths(status_out) if code == 0 else []
        if dirty and not dirty_ok:
            return {"status": "hata", "precheck": True,
                    "error_tr": "Çalışma kopyasında commit edilmemiş değişiklikler var (" + ", ".join(dirty[:5])
                                + "); Claude çalıştırılmadı. Önce commit + push edin ya da değişiklikleri geri alın"}
        code, out, err = _git(path, ["pull", "--ff-only"], timeout=180)
        if code != 0:
            if not dirty_ok:
                return {"status": "hata", "precheck": True,
                        "error_tr": f"git pull --ff-only başarısız: {(err or out)[:300]}"}
            pull_warnings.append("git pull --ff-only yapılamadı; Claude deponun bilgisayardaki hâliyle çalıştı: "
                                 f"{(err or out)[:200]}")
    code, status_out, _ = _git(path, ["status", "--porcelain=v1"])
    dirty_before = _porcelain_paths(status_out) if code == 0 else []
    _, head_before, _ = _git(path, ["rev-parse", "HEAD"])
    base: dict[str, Any] = {"branch": branch_name, "dirty_before": dirty_before, "head_before": head_before}
    try:
        result = runner.run_interactive(path, prompt, timeout_s=timeout_s, check_cancel=check_cancel,
                                        profile=profile, auto=auto)
    except ClaudeRunCancelled:
        return {**base, "status": "iptal", "error_tr": "Kullanıcı iptal etti"}
    except (ClaudeRunTimeout, ClaudeRunError) as exc:
        return {**base, "status": "hata", "error_tr": str(exc)}
    _, head_after, _ = _git(path, ["rev-parse", "HEAD"])
    if head_after != head_before:
        return {**base, "status": "hata", "head_after": head_after,
                "error_tr": "Claude bir commit yaptı (beklenmiyordu) — depo HEAD'i değişti, elle kontrol edin"}
    code2, status_after, _ = _git(path, ["status", "--porcelain=v1"])
    changed_after = _porcelain_paths(status_after) if code2 == 0 else []
    changed_files, warnings = describe_changes(path, changed_after, set(dirty_before))
    warnings = [*pull_warnings, *warnings]
    return {**base, "status": "tamam", "head_after": head_after, "changed_files": changed_files,
            "warnings": warnings, "diff": diff_text(path, changed_after)[:MAX_DIFF_CHARS], "result": result}


def describe_changes(path: Path, changed_paths: list[str],
                     dirty_before: set[str]) -> tuple[list[dict[str, Any]], list[str]]:
    scan = policy.scan_diff(changed_paths, allowed_glob_patterns=(), max_files=999_999, allow_sensitive=True)
    sensitive = set(scan.sensitive_files)
    changed_files = []
    for rel in changed_paths:
        code, numstat, _ = _git(path, ["diff", "--numstat", "--", rel])
        added = deleted = None
        if code == 0 and numstat:
            parts = numstat.split("\t")
            if len(parts) >= 2:
                added = None if parts[0] == "-" else int(parts[0])
                deleted = None if parts[1] == "-" else int(parts[1])
        changed_files.append({"path": rel, "added": added, "deleted": deleted,
                             "was_dirty_before": rel in dirty_before, "sensitive": rel in sensitive})
    warnings = []
    if sensitive:
        warnings.append("Hassas dosyalar değişti: " + ", ".join(sorted(sensitive)))
    already_dirty = [f["path"] for f in changed_files if f["was_dirty_before"]]
    if already_dirty:
        warnings.append("Bu dosyalar Claude'dan önce de değişmişti, hangi değişiklik kime ait ayırt"
                        " edilemez: " + ", ".join(already_dirty))
    return changed_files, warnings


def diff_text(path: Path, changed_paths: list[str]) -> str:
    if not changed_paths:
        return ""
    _, out, _ = _git(path, ["diff", "--", *changed_paths])
    return out


def revert_local(path: Path, to_revert: list[str], patch_file: Path) -> tuple[list[str], list[str]]:
    """Yalnız Claude'dan önce temiz olan dosyalar geri alınır; önce tam yama `patch_file`'a yedeklenir (kural 2)."""
    skipped: list[str] = []
    root = path.resolve()
    safe: list[str] = []
    for rel in to_revert:  # yollar sunucudan gelebilir: depo dışına (mutlak yol, `..`) asla dokunulmaz
        target = (path / rel).resolve()
        if Path(rel).is_absolute() or ".." in Path(rel).parts or not target.is_relative_to(root) or target == root:
            skipped.append(f"{rel} (depo dışı yol)")
        else:
            safe.append(rel)
    to_revert = safe
    if to_revert:
        _, text, _ = _git(path, ["diff", "--", *to_revert])
        patch_file.parent.mkdir(parents=True, exist_ok=True)
        patch_file.write_text(text, encoding="utf-8")
    reverted = []
    for rel in to_revert:
        code, _, _ = _git(path, ["ls-files", "--error-unmatch", rel])
        if code == 0:
            code, _, err = _git(path, ["checkout", "--", rel])
        else:
            try:
                (path / rel).unlink(missing_ok=True)
                code, err = 0, ""
            except OSError as exc:
                code, err = 1, str(exc)
        if code == 0:
            reverted.append(rel)
        else:
            skipped.append(f"{rel} ({err[:100]})")
    return reverted, skipped


def fix_needs(svc: Services, payload: dict[str, Any], project_id: int | None) -> AgentNeed | None:
    """Sunucu kipi: düzeltme, başlatan kişinin Claude CLI'li ve proje klasörü tanımlı ajanını bekler."""
    slug = svc.db.scalar("SELECT slug FROM projects WHERE id=?", (project_id,)) if project_id else None
    if not slug:
        return None
    return AgentNeed((caps.CLAUDE, caps.repo_cap(slug)), user_id=payload.get("user_id"),
                     agent_id=payload.get("agent_id"))


def fix_run_job(ctx: JobContext) -> dict[str, Any]:
    return ctx.svc.claude_fix.run_job(int(ctx.payload["run_id"]), ctx)


__all__ = ["ClaudeFix", "ClaudeFixError", "execute_local", "fix_needs", "fix_run_job", "revert_local"]
