# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Yapay zekâ ile kurulum (çekirdek tarafı).

Güvenlik düzeni: yardımcı (Claude Code, Codex…) DevKubbe API'sine erişmez ve belirteç almaz. Kullanıcıyla konuşup yalnız
bir **kurulum planı** (JSON) üretir. Plan güvenilmeyen girdidir: `parse_plan` boyut/derinlik sınırıyla okur, bilinmeyen
alanı reddeder; `check` her projeyi bu kurulumun gerçek durumuyla karşılaştırıp önizler; `apply` yalnız kullanıcının
ayrı isteğiyle çalışır ve gördüğü planın özeti (`digest`) tutmuyorsa reddeder. Dosyanın oluşması hiçbir şeyi başlatmaz.
Planda silme, yayın, kullanıcı, kural etkinleştirme, anahtar/parola alanı yoktur.

Oturum her başlatmada veri klasöründeki yeni, boş bir klasörde açılır: `<veri>/setup-assistant/<zaman>-<rastgele>/`.
İstem oraya `setup-prompt.md` olarak yazılır (komut satırına yalnız kısa ve sabit bir cümle gider), plan aynı klasörde
`setup-plan.json` dosyasından okunur. İzin atlatan bayrak eklenmez; yardımcının kendi izin soruları açık kalır.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import secrets
import threading
import unicodedata
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from pcc.i18n import current_lang, error_message, error_path
from pcc.projects import ProjectError, normalize_host
from pcc.setup import SetupError
from pcc.setup_prompt import build_prompt
from pcc.strategy.schema import StrategyValidationError, load_text
from pcc.terminal import catalog
from pcc.terminal.conpty import IS_WINDOWS

if TYPE_CHECKING:
    from pcc.services import Services

log = logging.getLogger("pcc.setup")

PLAN_SCHEMA = "devkubbe.setup-plan/v1"
PURPOSES = ("site", "blog", "mobil", "gelistirme", "hepsi")   # arayüzdeki `PURPOSES` ile aynı
MAX_PROJECTS = 20
MAX_PLAN_CHARS = 64_000
MAX_PLAN_BYTES = 256 * 1024
MAX_ERRORS = 20
PROMPT_FILE = "setup-prompt.md"
PLAN_FILE = "setup-plan.json"
WORK_DIR = "setup-assistant"
RECENT = timedelta(hours=24)    # çekirdek yeniden başladıysa bu süredeki son klasörün planı okunur
_WORK_NAME = re.compile(r"^(\d{8}-\d{12})-[0-9a-f]{8}$")
_FENCE = re.compile(r"```[a-zA-Z]*[ \t]*\r?\n(.*?)```", re.S)
_BAD_PATH_CHARS = re.compile(r'[<>"|?*]')

# Komut satırına giden tek metin: kısa, sabit, ASCII. Asıl istem dosyadadır.
FIRST_PROMPT = {"tr": f"{PROMPT_FILE} metnini oku, sonra bana ilk soruyu sor.",
                "en": f"Read {PROMPT_FILE}, then ask me the first question."}
# İlk iletiyi etkileşimli oturumda alan araçlar. Listede olmayan araç değişkensiz açılır; ileti arayüzde gösterilir ve
# kullanıcı kendisi yazar (terminale otomatik yazılmaz: açılıştaki güven sorusunu Enter'la onaylayabilirdi).
_FIRST_PROMPT_ARGS: dict[str, tuple[str, ...]] = {
    "claude": (), "codex": (), "gemini": ("-i",), "qwen": ("-i",), "copilot": ("-i",), "opencode": ("--prompt",)}


class SetupPlanInvalid(ValueError):
    """Plan okunamadı ya da doğrulanamadı (422). `errors`: [{path, message}]."""

    def __init__(self, errors: list[dict[str, str]]) -> None:
        super().__init__("Kurulum planı geçersiz")
        self.errors = errors


class SetupPlanChanged(ValueError):
    """Onaylanan plan ile uygulanacak plan aynı değil (409)."""


# --- şema ------------------------------------------------------------------------------------------------------
def _clean_text(value: str, *, newline: bool = False) -> str:
    """Denetim, görünmez ve yön değiştiren karakterler reddedilir: kullanıcı onayladığı metnin tamamını görmelidir."""
    for ch in value:
        if ch == "\n" and newline:
            continue
        if unicodedata.category(ch) in ("Cc", "Cf", "Cs", "Zl", "Zp"):
            raise ValueError("görünmeyen ya da denetim karakteri içeremez")
    return value


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class PlanProject(_Strict):
    name: str = Field(min_length=1, max_length=120)
    domain: str | None = Field(default=None, max_length=253)
    folder: str | None = Field(default=None, max_length=1000)
    first_crawl: bool

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        return _clean_text(v)

    @field_validator("domain")
    @classmethod
    def _domain(cls, v: str | None) -> str | None:
        return normalize_host(_clean_text(v)) if v else None

    @field_validator("folder")
    @classmethod
    def _folder(cls, v: str | None) -> str | None:
        """Yalnız biçim denetimi; diske bakılmaz. Ağ yolu (\\\\sunucu\\...) reddedilir: yoklamak bile Windows'un oturum
        bilgisini o sunucuya göndermesine yol açar."""
        if not v:
            return None
        _clean_text(v)
        if v.startswith(("\\\\", "//", "\\/", "/\\")):
            raise ValueError("ağ ya da aygıt yolu olamaz; bu bilgisayardaki bir klasörün yolu yazılmalı")
        if ".." in re.split(r"[\\/]", v):
            raise ValueError("klasör yolunda '..' olamaz")
        if not (PureWindowsPath(v).is_absolute() or PurePosixPath(v).is_absolute()):
            raise ValueError("klasör yolu tam yol olmalı (ör. C:\\projeler\\site)")
        if _BAD_PATH_CHARS.search(v) or ":" in v[2:]:
            raise ValueError("klasör yolunda geçersiz karakter var")
        return v

    @model_validator(mode="after")
    def _one_of(self) -> PlanProject:
        if not self.domain and not self.folder:
            raise ValueError("alan adı ya da klasörden en az biri yazılmalı")
        return self


class SetupPlan(_Strict):
    schema_: Literal["devkubbe.setup-plan/v1"] = Field(alias="schema")
    purposes: list[Literal["site", "blog", "mobil", "gelistirme", "hepsi"]] = Field(min_length=1, max_length=5)
    projects: list[PlanProject] = Field(max_length=MAX_PROJECTS)
    notes: str = Field(default="", max_length=500)

    @field_validator("purposes")
    @classmethod
    def _purposes(cls, v: list[str]) -> list[str]:
        return ["hepsi"] if "hepsi" in v else [p for p in PURPOSES if p in v]

    @field_validator("notes")
    @classmethod
    def _notes(cls, v: str) -> str:
        return _clean_text(v.replace("\r\n", "\n").replace("\t", " "), newline=True)

    @model_validator(mode="after")
    def _unique(self) -> SetupPlan:
        domains = [_site_key(p.domain) for p in self.projects if p.domain]
        if len(domains) != len(set(domains)):
            raise ValueError("aynı alan adı birden çok projede geçiyor")
        folders = [_path_key(p.folder) for p in self.projects if p.folder]
        if len(folders) != len(set(folders)):
            raise ValueError("aynı klasör birden çok projede geçiyor")
        return self


def _site_key(host: str) -> str:
    """www'lu ve www'suz adres aynı sitedir."""
    return host.removeprefix("www.")


def _path_key(path: str) -> str:
    return os.path.normcase(os.path.normpath(path.replace("/", os.sep)))


def _error(path: str, message: str) -> dict[str, str]:
    """Hata satırı: planın içinden gelen metin kısaltılır ve görünmeyen karakterlerden arındırılır."""
    def safe(text: str) -> str:
        text = "".join("?" if unicodedata.category(c) in ("Cc", "Cf", "Cs", "Zl", "Zp") else c for c in text[:400])
        return text if len(text) <= 300 else text[:299] + "…"

    return {"path": safe(path), "message": safe(message)}


def parse_plan(text: str) -> SetupPlan:
    """Güvenilmeyen metinden doğrulanmış plan. Sohbetten kopyalanan metindeki tek kod bloğu da kabul edilir."""
    if len(text) > MAX_PLAN_CHARS:
        raise SetupPlanInvalid([_error("(belge)", "plan çok büyük")])
    body = text.lstrip("\ufeff").strip()
    if not body:
        raise SetupPlanInvalid([_error("(belge)", "plan boş")])
    if not body.startswith("{"):
        blocks = _FENCE.findall(body)
        if len(blocks) > 1:
            raise SetupPlanInvalid(
                [_error("(belge)", "metinde birden çok kod bloğu var; yalnız plan bloğunu yapıştırın")])
        if blocks:
            body = blocks[0].strip()
    try:
        data = load_text(body, "json")
    except StrategyValidationError as exc:
        if isinstance(exc.__cause__, json.JSONDecodeError):  # ayrıştırıcının iletisi İngilizce ve kullanıcıya yabancı
            raise SetupPlanInvalid([_error(exc.errors[0]["path"], (
                "metin geçerli bir plan değil; yardımcıdan planı yeniden yazmasını isteyin"))]) from exc
        raise SetupPlanInvalid([_error(e["path"], e["message"]) for e in exc.errors[:MAX_ERRORS]]) from exc
    if not isinstance(data, dict):
        raise SetupPlanInvalid([_error("(belge)", "belge bir nesne (anahtar: değer) olmalı")])
    try:
        return SetupPlan.model_validate(data)
    except ValidationError as exc:
        errors = exc.errors(include_url=False)[:MAX_ERRORS]
        raise SetupPlanInvalid([_error(error_path(tuple(e.get("loc", ()))), error_message(e)) for e in errors]) from exc


def plan_digest(plan: SetupPlan) -> str:
    """Doğrulanmış planın içerik özeti: kullanıcının gördüğü ile uygulananın aynı olduğunu gösterir."""
    raw = json.dumps(plan.model_dump(by_alias=True), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


# --- servis ----------------------------------------------------------------------------------------------------
class SetupAssistant:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self._start_lock = threading.Lock()
        self._apply_lock = threading.Lock()

    @property
    def base(self) -> Path:
        return self.svc.paths.root / WORK_DIR

    # --- durum ----------------------------------------------------------------------------------------
    def _unavailable(self) -> str | None:
        """Bu kurulumda oturum açılamıyorsa nedeni (Türkçe); açılabiliyorsa None."""
        if self.svc.cfg.server:
            return ("Yapay zekâ yardımcısı sunucuda açılamaz; istemi kopyalayıp kendi yardımcınıza verin ve "
                    "hazırladığı planı buraya yapıştırın")
        if not IS_WINDOWS:
            return ("Yapay zekâ yardımcısı DevKubbe içinden yalnız Windows'ta açılır; istemi kopyalayıp kendi "
                    "yardımcınıza verin ve hazırladığı planı buraya yapıştırın")
        return None

    def status(self) -> dict[str, Any]:
        reason = self._unavailable()
        tools: list[dict[str, Any]] = []
        if reason is None:
            tools = [{"id": t["id"], "label": t["label"], "available": t["available"], "hint": t["hint"],
                      "auto_start": t["id"] in _FIRST_PROMPT_ARGS}
                     for t in self.svc.terminal.tools()["tools"] if t["kind"] == "ai"]
            if not any(t["available"] for t in tools):
                reason = ("Bu bilgisayarda tanınan bir yapay zekâ yardımcısı bulunamadı; istemi kopyalayıp "
                          "kullandığınız bir sohbet yardımcısına yapıştırabilirsiniz")
        return {"desktop": not self.svc.cfg.server, "folders_allowed": not self.svc.cfg.server,
                "can_start": reason is None, "reason_tr": reason, "tools": tools, "session": self._session(),
                "first_message": FIRST_PROMPT[current_lang()],
                "purposes": list(PURPOSES), "max_projects": MAX_PROJECTS}

    def _setup_sessions(self) -> list[dict[str, Any]]:
        if self._unavailable() is not None:
            return []
        base = _path_key(str(self.base))
        return [s for s in self.svc.terminal.list() if _path_key(str(Path(s["cwd"]).parent)) == base]

    def _session(self) -> dict[str, Any] | None:
        """En son kurulum oturumu (terminalden yeniden başlatılmış olsa da klasöründen tanınır)."""
        sessions = self._setup_sessions()
        return sessions[-1] if sessions else None

    # --- istem ----------------------------------------------------------------------------------------
    def _state(self) -> dict[str, Any]:
        """İsteme giren durum: yalnız sayılar. Proje adı, alan adı, yol yazılmaz (gizlilik; talimata dönüşmesin)."""
        projects = self.svc.projects.list()
        crawled = int(self.svc.db.scalar(
            "SELECT count(DISTINCT j.value) FROM crawl_runs r, json_each(r.project_ids_json) j"
            " WHERE r.status IN ('completed', 'partial') AND j.value IN (SELECT id FROM projects"
            " WHERE status<>'archived')") or 0)
        return {"projects": len(projects), "crawled": crawled, "desktop": not self.svc.cfg.server,
                "rules": bool(self.svc.strategies.setup_status()["active_assignments"])}

    def prompt(self, lang: str | None = None, *, to_file: bool = False) -> dict[str, Any]:
        """Kopyalanacak istem: plan sohbete kod bloğu olarak yazılır, kullanıcı DevKubbe'ye yapıştırır."""
        lang = lang or current_lang()
        text = build_prompt(lang, to_file=to_file, folders=not self.svc.cfg.server, state=self._state(),
                            schema=PLAN_SCHEMA, max_projects=MAX_PROJECTS, plan_file=PLAN_FILE)
        return {"lang": lang, "text": text}

    # --- oturum ---------------------------------------------------------------------------------------
    def start(self, tool: str, *, lang: str | None = None, cols: int = 120, rows: int = 30) -> dict[str, Any]:
        reason = self._unavailable()
        if reason is not None:
            raise SetupError(reason)
        # Yalnız tanınan araçlar: kullanıcının elle eklediği komut izin atlatan bayrak taşıyor olabilir.
        if tool not in {t.id for t in catalog.AI_TOOLS}:
            raise SetupError("Kurulum yardımcısı olarak yalnız tanınan yapay zekâ araçları açılabilir")
        lang = lang or current_lang()
        first = FIRST_PROMPT[lang]
        prefix = _FIRST_PROMPT_ARGS.get(tool)
        with self._start_lock:
            running = next((s for s in self._setup_sessions() if s["state"] == "running"), None)
            if running is not None:
                if running["tool"] != tool:
                    raise SetupError(f"Kurulum yardımcısı zaten açık ({running['label']}); önce onu kapatın")
                return {"session": running, "reused": True, "first_message": first,
                        "first_message_sent": prefix is not None}
            folder = self._new_folder()
            prompt_file = folder / PROMPT_FILE
            try:
                prompt_file.write_text(self.prompt(lang, to_file=True)["text"], encoding="utf-8", newline="\n")
                session = self.svc.terminal.open(
                    tool, cwd=str(folder), title="AI setup" if lang == "en" else "Yapay zekâ ile kurulum",
                    cols=cols, rows=rows, extra_args=(*prefix, first) if prefix is not None else ())
            except Exception:
                with suppress(OSError):  # açılmayan oturumun az önce oluşturulan klasörü (boşsa) kaldırılır
                    prompt_file.unlink(missing_ok=True)
                    folder.rmdir()
                raise
        self.svc.audit.record(
            "setup.assistant_start", f"Kurulum yardımcısı açıldı: {session['label']}", actor_type="user",
            actor="kullanici", entity_type="terminal", entity_id=session["id"], details={"arac": tool, "dil": lang},
            risk="B")
        return {"session": session, "reused": False, "first_message": first, "first_message_sent": prefix is not None}

    def _new_folder(self) -> Path:
        folder = self.base / f"{datetime.now(UTC):%Y%m%d-%H%M%S%f}-{secrets.token_hex(4)}"
        try:
            self.base.mkdir(exist_ok=True)
            folder.mkdir()
        except OSError as exc:
            raise SetupError(f"Kurulum klasörü oluşturulamadı ({type(exc).__name__})") from exc
        return folder

    def _current_folder(self) -> Path | None:
        """Son oturumun klasörü; ad zamanla başladığından sıralama yeterlidir. Eski klasörler silinmez, okunmaz."""
        try:
            names = sorted(p.name for p in self.base.iterdir() if _WORK_NAME.match(p.name) and p.is_dir())
        except OSError:
            return None
        if not names:
            return None
        created = datetime.strptime(names[-1][:21], "%Y%m%d-%H%M%S%f").replace(tzinfo=UTC)
        return self.base / names[-1] if datetime.now(UTC) - created <= RECENT else None

    # --- plan okuma -----------------------------------------------------------------------------------
    def _read_file(self) -> tuple[str, str] | None:
        """(metin, yazılma zamanı); dosya henüz yoksa None. Bağlantı (symlink/junction) izlenmez, boyut sınırlıdır."""
        if self.svc.cfg.server:
            return None
        folder = self._current_folder()
        if folder is None:
            return None
        path = folder / PLAN_FILE
        try:
            if path.is_symlink() or path.is_junction() or folder.is_junction():
                raise SetupPlanInvalid([_error("(belge)", "plan dosyası bir bağlantı olamaz")])
            if not path.is_file():
                return None
            with path.open("rb") as fh:
                raw = fh.read(MAX_PLAN_BYTES + 1)
                written = datetime.fromtimestamp(os.fstat(fh.fileno()).st_mtime, UTC).isoformat(timespec="seconds")
        except OSError as exc:
            raise SetupPlanInvalid([_error("(belge)", f"plan dosyası okunamadı ({type(exc).__name__})")]) from exc
        if len(raw) > MAX_PLAN_BYTES:
            raise SetupPlanInvalid([_error("(belge)", "plan çok büyük")])
        # PowerShell 5 yönlendirmesi dosyayı UTF-16 yazar.
        encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        try:
            return raw.decode(encoding), written
        except UnicodeDecodeError as exc:
            raise SetupPlanInvalid([_error("(belge)", "plan dosyası UTF-8 değil")]) from exc

    def read_plan(self) -> dict[str, Any]:
        """Çalışma klasöründeki plan (arayüz yoklar). Hiçbir şey başlatmaz."""
        try:
            found = self._read_file()
        except SetupPlanInvalid as exc:
            return self._view("invalid", "file", errors=exc.errors)
        if found is None:
            return self._view("none", "file")
        return self._checked(found[0], "file", found[1])

    def check_text(self, text: str) -> dict[str, Any]:
        """Yapıştırılan planın doğrulaması ve önizlemesi."""
        return self._checked(text, "text", None)

    def _checked(self, text: str, source: str, written_at: str | None) -> dict[str, Any]:
        try:
            plan = parse_plan(text)
        except SetupPlanInvalid as exc:
            return self._view("invalid", source, errors=exc.errors, written_at=written_at)
        items = [self._preview(p) for p in plan.projects]
        return self._view("ready", source, written_at=written_at, digest=plan_digest(plan), plan={
            "purposes": plan.purposes, "projects": items, "notes": plan.notes,
            "counts": {k: sum(1 for i in items if i["state"] == k) for k in ("new", "exists", "problem")}})

    @staticmethod
    def _view(state: str, source: str, *, errors: list[dict[str, str]] | None = None, digest: str | None = None,
              plan: dict[str, Any] | None = None, written_at: str | None = None) -> dict[str, Any]:
        return {"state": state, "source": source, "written_at": written_at, "errors": errors or [], "digest": digest,
                "plan": plan}

    # --- proje denetimi -------------------------------------------------------------------------------
    def _existing(self, p: PlanProject) -> tuple[dict[str, Any], list[str]] | None:
        """Aynı alan adı ya da klasör kayıtlıysa o proje ve kullanıcıya not. Kayıtlı projeye dokunulmaz; planda olup
        projede olmayan klasör/alan adı eklenmez, bu açıkça söylenir."""
        by_folder = self._folder_owner(p.folder) if p.folder else None
        if p.domain:
            bare = _site_key(p.domain)
            row = self.svc.db.one(
                "SELECT p.id, p.name, p.slug, p.status FROM project_hosts h JOIN projects p ON p.id=h.project_id"
                " WHERE h.host IN (?, ?) ORDER BY h.host=? DESC LIMIT 1", (bare, f"www.{bare}", p.domain))
            if row:
                notes = ["Proje arşivde; görmek için Projeler sayfasından arşivden çıkarın."] \
                    if row["status"] == "archived" else []
                if p.folder and (by_folder is None or by_folder["id"] != row["id"]):
                    notes.append("Klasör bu projeye bağlanmadı; gerekirse Projeler sayfasından bağlayın.")
                return dict(row), notes
        if by_folder is not None:
            return by_folder, (["Alan adı bu projeye eklenmedi; gerekirse Projeler sayfasından ekleyin."]
                               if p.domain else [])
        return None

    def _folder_owner(self, folder: str) -> dict[str, Any] | None:
        wanted = _path_key(folder)
        for row in self.svc.db.query(
                "SELECT p.id, p.name, p.slug, p.status, json_extract(c.config_json, '$.path') AS path"
                " FROM project_connections c JOIN projects p ON p.id=c.project_id"
                " WHERE c.kind='repo' AND p.status<>'archived'"
                " UNION ALL SELECT id, name, slug, status, local_repo_path FROM projects WHERE status<>'archived'"
                # Git deposu olmayan klasör projeye bağlanmaz: hangi klasörden eklendiği yalnız denetim kaydındadır.
                " UNION ALL SELECT p.id, p.name, p.slug, p.status, json_extract(a.details_json, '$.klasor')"
                " FROM audit_logs a JOIN projects p ON p.id=a.project_id"
                " WHERE a.action='setup.add_project' AND p.status<>'archived' AND coalesce(p.local_repo_path, '')=''"
                " AND NOT EXISTS (SELECT 1 FROM project_connections c WHERE c.project_id=p.id AND c.kind='repo')"):
            if row["path"] and _path_key(row["path"]) == wanted:
                return dict(row)
        return None

    def _folder_problem(self, folder: str) -> str | None:
        if self.svc.cfg.server:
            return "Klasör yalnız masaüstü uygulamasında eklenir; sunucuda projeyi yalnız alan adıyla ekleyin"
        path = Path(folder)
        try:
            if not path.is_absolute() or not path.is_dir():
                return f"Klasör bulunamadı: {folder}"
            candidates = {_path_key(folder), _path_key(str(path.resolve()))}
            data = _path_key(str(self.svc.paths.root.resolve()))
            home = _path_key(str(Path.home()))
        except (OSError, RuntimeError, ValueError):
            return f"Klasör okunamadı: {folder}"
        windows = _path_key(os.environ.get("SYSTEMROOT") or "C:\\Windows")
        for c in candidates:
            if Path(c).parent == Path(c) or c == home:
                return "Bu klasör çok geniş; yalnız projenin kendi klasörünü seçin"
            if Path(data).is_relative_to(c) or Path(c).is_relative_to(data):
                return "DevKubbe'nin kendi veri klasörü proje olarak eklenemez"
            if Path(c).is_relative_to(windows):
                return "Windows klasörü proje olarak eklenemez"
        return None

    def _preview(self, p: PlanProject) -> dict[str, Any]:
        out: dict[str, Any] = {
            "name": p.name, "domain": p.domain, "folder": p.folder, "first_crawl": p.first_crawl, "state": "new",
            "will_crawl": False, "project_id": None, "project_name": None, "problem_tr": None, "notes_tr": []}
        existing = self._existing(p)
        if existing is not None:
            row, notes = existing
            out.update(state="exists", project_id=row["id"], project_name=row["name"], notes_tr=notes)
        elif p.folder and (problem := self._folder_problem(p.folder)):
            out.update(state="problem", problem_tr=problem)
        else:
            out["will_crawl"] = bool(p.domain) and p.first_crawl
            if p.first_crawl and not p.domain:
                out["notes_tr"].append("Alan adı olmadığı için ilk tarama yapılamaz.")
        return out

    # --- uygulama -------------------------------------------------------------------------------------
    def apply(self, *, source: str, digest: str, text: str | None = None) -> dict[str, Any]:
        """Kullanıcının onayladığı planı uygular. Plan bir kez okunur; özeti onaylanandan farklıysa hiçbir şey yapılmaz.
        Bir projenin hatası diğerlerini durdurmaz."""
        with self._apply_lock:
            if source == "file":
                found = self._read_file()
                if found is None:
                    raise SetupPlanChanged("Plan dosyası artık yok; planı yeniden hazırlatın")
                text = found[0]
            plan = parse_plan(text or "")
            if plan_digest(plan) != digest:
                raise SetupPlanChanged("Plan, onayladığınızdan farklı; yeni planı gözden geçirip yeniden onaylayın")
            results = [self._apply_one(p) for p in plan.projects]
        counts = {k: sum(1 for r in results if r["state"] == k) for k in ("created", "exists", "failed")}
        counts["crawls"] = sum(1 for r in results if r["crawl_started"])
        self.svc.audit.record(
            "setup.assistant_apply",
            f"Kurulum planı uygulandı: {counts['created']} proje eklendi, {counts['failed']} proje eklenemedi",
            actor_type="user", actor="kullanici", entity_type="setup_plan", entity_id=digest[:16],
            details={"kaynak": source, "ozet": digest, "amaclar": plan.purposes, **counts}, risk="B",
            result="error" if counts["failed"] else "ok")
        return {"digest": digest, "purposes": plan.purposes, "results": results, "counts": counts}

    def _apply_one(self, p: PlanProject) -> dict[str, Any]:
        out: dict[str, Any] = {
            "name": p.name, "domain": p.domain, "folder": p.folder, "state": "failed", "project_id": None, "slug": None,
            "crawl_started": False, "job_id": None, "notes_tr": [], "error_tr": None}
        try:
            view = self._preview(p)
            if view["state"] == "problem":
                out["error_tr"] = view["problem_tr"]
                return out
            if view["state"] == "exists":
                out.update(state="exists", project_id=view["project_id"], name=view["project_name"],
                           notes_tr=view["notes_tr"])
                return out
            if p.folder:
                made = self.svc.setup.add_project(p.folder, name=p.name, domain=p.domain, crawl=False)
                out["notes_tr"] = list(made["notes_tr"])
            else:
                made = self.svc.setup.add_domain(p.domain or "", name=p.name)
            out.update(state="created", project_id=made["project_id"], slug=made["slug"], name=made["name"])
        except ProjectError as exc:
            out["error_tr"] = str(exc)
            return out
        except Exception:
            log.exception("Kurulum planı: proje eklenemedi")
            out["error_tr"] = "Proje eklenemedi; ayrıntı günlükte"
            return out
        if view["will_crawl"]:
            try:
                out["job_id"] = self.svc.setup.start_first_crawl(made["project_id"], made["name"])
                out["crawl_started"] = True
            except Exception:
                log.exception("Kurulum planı: ilk tarama başlatılamadı")
                out["notes_tr"].append("Proje eklendi ama ilk tarama başlatılamadı; Projeler sayfasından başlatın.")
        return out
