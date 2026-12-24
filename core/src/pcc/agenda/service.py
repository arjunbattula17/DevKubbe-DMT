# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Kontrol Takvimi.

Kaynak dosya: `<proje klasörü>/.claude/takvim.json` (projedeki Claude oturumları yazar; PCC yalnız OKUR, asla
yazmaz — CLAUDE.md kural 7). PCC'de verilen kararlar (yapıldı/ertele/iptal) `calendar_items.override_*`
sütunlarında durur. Dosya maddeyi kapatırsa (yapildi/iptal) dosya kazanır. Dosyadan kaybolan madde silinmez,
`in_file=0` işaretlenir. Okunamayan dosya ya da hatalı madde için hiçbir şey uydurulmaz: hata kaynağa yazılır.
Faz 77: Claude'un takvim oturumundaki `[SONUÇ] <kimlik>: <karar>` satırları `calendar_items.claude_*` sütunlarına
işlenir (dosyaya yine yazılmaz); bkz. `parse_claude_results` ve `effective`.
"""

from __future__ import annotations

import json
import re
import secrets
from datetime import date, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pcc.context import resolve_actor
from pcc.strategy.schema import StrategyValidationError, load_text
from pcc.team.access import can_see, project_filter, visible_projects
from pcc.timeutil import now_iso, tr_now

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext
    from pcc.services import Services

FILE_REL = Path(".claude") / "takvim.json"
KINDS = ("olcum", "uygulama", "kontrol", "hatirlatma")
MODES = ("kod", "kontrol", "panel", "yok")
FILE_STATUSES = ("bekliyor", "yapildi", "iptal")
MAX_FILE_BYTES = 512 * 1024


class AgendaError(ValueError):
    """Kullanıcıya gösterilecek Türkçe hata."""


def tr_today() -> date:
    return tr_now().date()


def _date(value: Any, field: str, errors: list[str], where: str) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        errors.append(f"{where}: '{field}' YYYY-AA-GG biçiminde metin olmalı")
        return None
    try:
        return date.fromisoformat(value).isoformat() if len(value) == 10 else _bad_date(field, errors, where)
    except ValueError:
        return _bad_date(field, errors, where)


def _bad_date(field: str, errors: list[str], where: str) -> None:
    errors.append(f"{where}: '{field}' geçerli bir tarih değil (YYYY-AA-GG)")
    return None


def _text(value: Any, field: str, errors: list[str], where: str, *, required: bool = False,
          limit: int = 4000) -> str | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            errors.append(f"{where}: '{field}' zorunlu")
        return None
    if not isinstance(value, str):
        errors.append(f"{where}: '{field}' metin olmalı")
        return None
    return value.strip()[:limit]


def parse_file(text: str) -> tuple[list[dict[str, Any]], list[str], set[str]]:
    """Dosyayı doğrular. Dönüş: (geçerli maddeler, Türkçe hatalar, hatalı ama kimliği okunabilen maddeler).

    Dosya bütünüyle okunamazsa AgendaError fırlatır."""
    try:
        data = load_text(text, "json")
    except StrategyValidationError as exc:
        raise AgendaError("; ".join(f"{e['path']}: {e['message']}" for e in exc.errors)) from exc
    if not isinstance(data, dict):
        raise AgendaError("Dosyanın kökü bir JSON nesnesi olmalı")
    if data.get("surum") != 1:
        raise AgendaError("'surum' 1 olmalı")
    raw = data.get("isler")
    if not isinstance(raw, list):
        raise AgendaError("'isler' bir liste olmalı")
    items: list[dict[str, Any]] = []
    errors: list[str] = []
    broken: set[str] = set()
    seen: set[str] = set()
    for n, it in enumerate(raw, 1):
        where = f"{n}. madde"
        if not isinstance(it, dict):
            errors.append(f"{where}: nesne olmalı")
            continue
        errs: list[str] = []
        ext_id = _text(it.get("id"), "id", errs, where, required=True, limit=120)
        if ext_id:
            where = f"{n}. madde ({ext_id})"
            if ext_id in seen:
                errs.append(f"{where}: aynı 'id' dosyada birden fazla kez geçiyor")
            seen.add(ext_id)
        title = _text(it.get("baslik"), "baslik", errs, where, required=True, limit=300)
        kind = it.get("tur")
        if kind not in KINDS:
            errs.append(f"{where}: 'tur' şunlardan biri olmalı: {', '.join(KINDS)}")
        status = it.get("durum", "bekliyor")
        if status not in FILE_STATUSES:
            errs.append(f"{where}: 'durum' şunlardan biri olmalı: {', '.join(FILE_STATUSES)}")
        due = _date(it.get("tarih"), "tarih", errs, where)
        deadline = _date(it.get("son_tarih"), "son_tarih", errs, where)
        condition = _text(it.get("kosul"), "kosul", errs, where)
        if due is None and condition is None and "tarih" not in " ".join(errs):
            errs.append(f"{where}: 'tarih' ya da 'kosul' alanlarından en az biri gerekli")
        if due and deadline and deadline < due:
            errs.append(f"{where}: 'son_tarih' 'tarih'ten önce olamaz")
        deps = it.get("bagli") or []
        if not isinstance(deps, list) or not all(isinstance(d, str) for d in deps):
            errs.append(f"{where}: 'bagli' metin listesi olmalı")
            deps = []
        code = it.get("kod")
        if code is not None and not isinstance(code, bool):
            errs.append(f"{where}: 'kod' true ya da false olmalı")
        mode = it.get("claude")
        if mode is not None and mode not in MODES:
            errs.append(f"{where}: 'claude' şunlardan biri olmalı: {', '.join(MODES)}")
        if errs:
            errors.extend(errs)
            if ext_id:
                broken.add(ext_id)
            continue
        items.append({
            "ext_id": ext_id, "title": title, "description": _text(it.get("aciklama"), "aciklama", errs, where),
            "kind": kind, "due_date": due, "deadline": deadline, "condition_tr": condition, "deps": deps,
            "file_status": status, "file_added": _text(it.get("eklendi"), "eklendi", errs, where, limit=40),
            "file_closed": _text(it.get("kapandi"), "kapandi", errs, where, limit=40),
            "file_result": _text(it.get("sonuc"), "sonuc", errs, where),
            "file_code": None if code is None else int(code), "file_mode": mode,
            "file_prompt": _text(it.get("istem"), "istem", errs, where),
            "file_user_step": _text(it.get("kullanici_adimi"), "kullanici_adimi", errs, where, limit=500),
        })
    return items, errors, broken


# Faz 51/51b: maddeyi Claude yapabilir mi, nasıl? "kod" = depodaki dosyaları düzenler; "kontrol" = canlı siteyi
# tarayıcı/web araçlarıyla kendisi kontrol eder, dosya düzenlemez; "panel" (Faz 97, kullanıcı kararı 2026-12-13) =
# Search Console, Coolify, Bing Webmaster gibi web panelindeki işi Yönetim Chrome'da kendisi yapar (tıklayabilir);
# "yok" = kullanıcının kararı, parola/giriş ya da ölçüm verisi gerektirir. Dosyada yazılmamışsa başlık ve türden
# tahmin edilir.
_USER_MARKERS = ("karar", "onay", "şifre", "anahtar", "push", "kurulum", "cloudflare", "waf", "kod değil", "semrush",
                 "indexnow", "panelinde", "deneme", "sms")
_LIVE_MARKERS = ("canlı", "deploy sonrası", "yayın sonrası", "doğrula", "kontrol et", "testi", "uçtan uca", "duyuru")
_DATA_MARKERS = ("ölç", "gsc", "search console")
_CODE_MARKERS = ("güncelle", "yayına al", "düzelt", "ekle", "kaldır", "çevir", "taşı", "entegre", "yerleştir",
                 "işle", "genişlet", "değiştir", "yaz ", "hazırla")


# Faz 97: panel işi işaretleri başlıkta ya da kullanıcı adımında aranır (eski maddelerde "Search Console'da ...
# 'Dizine eklenmesini iste'ye bas" kullanıcı adımı olarak yazıldı). Karar, parola/giriş, kullanıcının bilgisi ya da
# push gerektiren madde panel işi sayılmaz.
_PANEL_MARKERS = ("dizine ekle", "dizine eklenmesini", "url denetimi", "yeniden tarama iste", "search console'da",
                  "manuel işlem", "coolify", "yeniden dağıt", "bing webmaster", "play console'da", "yönetim chrome")
_PANEL_BLOCKERS = ("karar", "isteyip istemediğine", "istiyorsan", "şifre", "parola", "anahtar", ".p8", "giriş yap",
                   "kaydol", "robot", "değişiklikleri gönder", "numaranı", "fenomen", "ödeme", "sen aç",
                   "mülkünü", "bağla", "başarısız olursa", "github'a gönder", "gönder (push)", "dağıtma yapma",
                   "sanal pos")


def panel_hint(title: str, user_step: str | None = None) -> bool:
    """Madde Yönetim Chrome'daki bir panelde Claude'un kendisinin yapabileceği bir iş mi (Faz 97)."""
    text = " ".join(x for x in (title, user_step or "") if x)
    t = _tr_lower(text) + " " + text.lower() + " "
    return any(m in t for m in _PANEL_MARKERS) and not any(m in t for m in _PANEL_BLOCKERS)


def _tr_lower(text: str) -> str:
    return text.replace("I", "ı").replace("İ", "i").lower()


def guess_mode(kind: str, title: str, *, allow_code: bool = True, user_step: str | None = None) -> str:
    # Türkçe küçültme "IndexNow"u "ındexnow" yapar; marka adları için düz küçültme de aranır.
    t = _tr_lower(title) + " " + title.lower() + " "
    # Panel işi önce: "push sonrası Search Console'da dizine ekleme iste" Claude'un işidir (canlıda mı, önce bakar).
    if kind != "olcum" and panel_hint(title, user_step):
        return "panel"
    if any(m in t for m in _USER_MARKERS):
        return "yok"
    if kind == "hatirlatma":
        return "yok"
    if any(m in t for m in _LIVE_MARKERS):
        return "kontrol"
    if kind == "olcum" or any(m in t for m in _DATA_MARKERS):
        return "yok"
    if allow_code and (kind == "uygulama" or any(m in t for m in _CODE_MARKERS)):
        return "kod"
    return "kontrol" if kind == "kontrol" else "yok"


OWNERS = ("kullanici", "claude", "olcum")


def owner_of(mode: str, kind: str, *, user_step: str | None = None, waiting: bool = False) -> str:
    """Faz 86: maddeyi kimin yapacağı (arayüzde "Senin işlerin / Claude'un işleri / Ölçümler").
    "kullanici" = kullanıcının yapması ya da karar vermesi gereken bir şey var (dosyada `kullanici_adimi` yazılı,
    Claude "kullanıcı" dedi ya da Claude'un yapamadığı ölçüm dışı madde); "claude" = kod işi / canlı kontrol;
    "olcum" = zamanı gelince sonucu okunacak ölçüm: kullanıcıdan iş beklemez ("senin işin" sayılmaz).
    Faz 97: panel işinde kullanıcı adımı yazılı olsa da işi Claude Yönetim Chrome'da yapar; Claude denedikten sonra
    "kullanıcı" derse (giriş düşmüş, karar gerekiyor) yine kullanıcının işidir."""
    if waiting or (user_step and mode != "panel"):
        return "kullanici"
    if mode != "yok":
        return "claude"
    return "olcum" if kind == "olcum" else "kullanici"


def mode_decision(row: dict[str, Any]) -> tuple[str, str]:
    """(kip, kaynak): dosyadaki "claude" alanı > "kod": true > PCC'deki düzeltme > tahmin. Eski "kod": false
    alanı yalnız kod işini dışlar (madde yine de canlı kontrol olabilir).
    Faz 97: dosyadaki "yok" ve "kontrol" Yönetim Chrome kipinden önce yazıldı ("dış panel = Claude yapamaz"):
    madde panel işiyse (başlık/kullanıcı adımı) "panel" sayılır; dosyadaki "yok" DevKubbe'den de değiştirilebilir."""
    file_mode = row.get("file_mode")
    user_step = row.get("file_user_step")
    if file_mode in ("yok", "kontrol") and row["kind"] != "olcum" and panel_hint(row["title"], user_step):
        return "panel", "guess"
    if file_mode and file_mode != "yok":
        return file_mode, "file"
    if row.get("file_code") == 1:
        return "kod", "file"
    if row.get("override_mode"):
        return row["override_mode"], "pcc"
    if file_mode == "yok":
        return "yok", "file"
    return guess_mode(row["kind"], row["title"], allow_code=row.get("file_code") != 0, user_step=user_step), "guess"


# ==== Faz 77: Claude'un madde başına sonucu =====================================================================
# Karar sözcükleri (istemde aynı sözcükler istenir, bkz. claude.package.build_calendar_prompt). "yapildi" madde
# push beklemeden kapanmış görünür; "kullanici" toplu başlatmaya girmez; kalanlar sonraki deneme gününe ertelenir.
CLAUDE_VERDICTS = ("yapildi", "bekliyor", "kullanici", "sorun", "yapilamadi")
_DEFER_VERDICTS = ("bekliyor", "sorun", "yapilamadi")
# Claude sonraki günü yazmadıysa kaç gün sonra yeniden denenir.
_DEFAULT_DEFER_DAYS = {"bekliyor": 3, "sorun": 3, "yapilamadi": 2}
_MAX_DEFER_DAYS = 90
_RESULT_LINE = re.compile(r"^\s*(?:[-*>]\s*)?\**\[SONU[ÇC]\]\**\s*`?(?P<id>[^\s:`*]+)`?\s*\**\s*:\s*(?P<rest>.*)$")
_NEXT = re.compile(r"\(?\s*SONRAK[İI]\s*(?:KONTROL|DENEME)?\s*:\s*(\d{4}-\d{2}-\d{2})\s*\)?", re.IGNORECASE)
_VERDICT_WORDS = (
    ("yapildi", ("yapıldı", "yapildi", "tamamlandı", "tamam", "bitti", "sorunsuz", "sorun yok")),
    ("kullanici", ("kullanıcı", "kullanici")),
    ("bekliyor", ("bekliyor", "koşul", "erken", "gerek yok")),
    ("sorun", ("sorun",)),
)


def _verdict_of(rest: str) -> str:
    w = _tr_lower(rest).lstrip(" *`\"'")
    for verdict, words in _VERDICT_WORDS:
        if any(w.startswith(x) for x in words):
            return verdict
    return "yapilamadi"  # "yapılamadı", "kısmen yapıldı" ve tanınmayan karar: bitmiş sayılmaz (kural 6)


def parse_claude_results(text: str | None, ext_ids: list[str], today: date) -> dict[str, dict[str, Any]]:
    """`[SONUÇ] <kimlik>: <karar> — <gerekçe> [SONRAKİ: YYYY-MM-DD]` satırları. Listede olmayan kimlik yok
    sayılır; aynı kimlik birden çok kez yazıldıysa sonuncusu geçerlidir. Dönüş: {kimlik: {verdict, note, next}};
    `next` yalnız ertelenen kararlarda (Claude'un yazdığı gün yarından önceyse ya da çok uzaksa varsayılan)."""
    wanted = set(ext_ids)
    out: dict[str, dict[str, Any]] = {}
    for line in (text or "").splitlines():
        m = _RESULT_LINE.match(line)
        if not m or m.group("id") not in wanted:
            continue
        rest = m.group("rest").strip()
        verdict = _verdict_of(rest)
        nxt = None
        if verdict in _DEFER_VERDICTS:
            day = None
            found = _NEXT.search(rest)
            if found:
                try:
                    day = date.fromisoformat(found.group(1))
                except ValueError:
                    day = None
            if day is None or day <= today or day > today + timedelta(days=_MAX_DEFER_DAYS):
                day = today + timedelta(days=_DEFAULT_DEFER_DAYS[verdict])
            nxt = day.isoformat()
        note = _NEXT.sub("", rest).strip().strip("*").strip()
        out[m.group("id")] = {"verdict": verdict, "note": note[:1000] or None, "next": nxt}
    return out


def _claude_valid(row: dict[str, Any]) -> bool:
    """Claude'un sonucu maddenin o anki dosya tarihine verilmişse geçerlidir (dosyada tarih değişince yeni iştir)."""
    return bool(row.get("claude_verdict")) and row.get("claude_due_for") == row.get("due_date")


def effective(row: dict[str, Any], today: date, *, waits_condition: bool = False) -> dict[str, Any]:
    """Maddenin geçerli durumu, tarihi ve takvim grubu. `waits_condition` (Faz 86): Claude'un yapmadığı koşullu
    madde ("fotoğraflar teslim edilince", "karar verirse"): tarihi geçince "gecikmiş" değil "koşula bağlı" sayılır —
    koşul sağlanmadan geçen tarih gecikme değildir."""
    claude = _claude_valid(row)
    if row["file_status"] in ("yapildi", "iptal"):
        status, closed_by = row["file_status"], "file"
    elif row["override_status"]:
        status, closed_by = row["override_status"], "pcc"
    elif claude and row["claude_verdict"] == "yapildi":
        status, closed_by = "yapildi", "claude"  # dosyadaki kapanış push'tan sonra görünür
    else:
        status, closed_by = "bekliyor", None
    due = row["override_due"] or row["due_date"]
    t = today.isoformat()
    # Claude denedi ama madde bitmedi: kullanıcı ayrıca ertelemediyse Claude'un sonraki deneme gününe kayar.
    deferred = bool(due and not row["override_due"] and claude and row["claude_verdict"] in _DEFER_VERDICTS
                    and row.get("claude_next") and row["claude_next"] > t)
    if deferred:
        due = max(due, row["claude_next"])
    week_end = (today + timedelta(days=7)).isoformat()
    if waits_condition and row.get("condition_tr") and due and due <= t and not row["override_due"]:
        return {"status": status, "closed_by": closed_by, "due": due, "late": False,
                "group": "closed" if status != "bekliyor" else "conditional"}
    late = bool(status == "bekliyor" and not deferred and (
        (row["deadline"] and row["deadline"] < t) or (due and due < t and not row["deadline"])))
    if status != "bekliyor":
        group = "closed"
    elif due is None:
        group = "conditional"
    elif late:
        group = "overdue"
    elif due <= t:
        group = "today"  # bugün ya da son tarihe kadar süren pencerenin içinde
    elif due <= week_end:
        group = "week"
    else:
        group = "later"
    return {"status": status, "closed_by": closed_by, "due": due, "late": late, "group": group}


# Maddeler, maddeden açılan son Claude çalışmasıyla (Faz 51) birlikte okunur. Madde → son çalışma eşlemesi bir
# kez toplanır: madde başına ilişkili alt sorgu (madde × çalışma × json_each) sunucuda listeyi 5-10 sn sürdürüyordu.
_ITEM_SQL = ("SELECT i.*, p.name AS project_name, r.id AS run_id, r.status AS run_status, r.review_state AS run_review"
             " FROM calendar_items i LEFT JOIN projects p ON p.id=i.project_id"
             " LEFT JOIN (SELECT j.value AS item_id, max(x.id) AS run_id FROM claude_fix_runs x,"
             "  json_each(x.calendar_item_ids_json) j WHERE x.calendar_item_ids_json != '[]' GROUP BY j.value) lr"
             "  ON lr.item_id=i.id"
             " LEFT JOIN claude_fix_runs r ON r.id=lr.run_id")


class Agenda:
    def __init__(self, svc: Services) -> None:
        self.svc = svc

    # --- kaynaklar ---------------------------------------------------------------------------
    def repo_roots(self) -> list[dict[str, Any]]:
        """Proje başına okunacak depo kökü (`id`, `slug`, `name`, `repo`): masaüstünde proje klasörü, sunucuda ana
        dalın kopyası. Gündem Radarı yazı kaydı da (`.claude/gundem-radari.json`) buradan okunur (Faz 75)."""
        return self._projects()

    def _projects(self) -> list[dict[str, Any]]:
        if self.svc.cfg.server:
            # Sunucuda proje klasörü yok: GitHub ana dalının salt-okunur kopyası (Faz 43, crawl/gitsnapshot).
            return self.svc.db.query(
                "SELECT p.id, p.slug, p.name, m.snapshot_path AS repo, m.snapshot_error FROM projects p"
                " JOIN repo_mirrors m"
                " ON m.project_id=p.id WHERE p.status != 'archived' AND m.snapshot_sha IS NOT NULL"
                " AND m.snapshot_path IS NOT NULL ORDER BY p.name COLLATE TR")
        rows = self.svc.db.query(
            "SELECT p.id, p.slug, p.name, coalesce(nullif(p.local_repo_path, ''),"
            " (SELECT json_extract(c.config_json, '$.path') FROM project_connections c"
            "  WHERE c.project_id=p.id AND c.kind='repo' ORDER BY c.id LIMIT 1)) AS repo"
            " FROM projects p WHERE p.status != 'archived' ORDER BY p.name COLLATE TR")
        return [r for r in rows if r["repo"]]

    def sync_all(self) -> dict[str, Any]:
        out = {"projects": 0, "items": 0, "errors": 0}
        for p in self._projects():
            res = self.sync_project(p["id"], Path(p["repo"]), stale=p.get("snapshot_error"))
            out["projects"] += 1
            out["items"] += res["items"]
            out["errors"] += len(res["errors"])
        return out

    def sync_project(self, project_id: int, repo: Path, *, stale: str | None = None) -> dict[str, Any]:
        """`stale` (sunucu): ana dalın kopyası yenilenemedi — eski dosya "okundu" diye gösterilmez (kural 6); kaynak
        hata olur, mevcut maddelere dokunulmaz."""
        path = repo / FILE_REL
        now = now_iso()
        status, errors, items, broken = "ok", [], [], set()
        if stale:
            status, errors = "error", [f"Sunucudaki depo kopyası güncellenemiyor, takvim eski hâliyle duruyor: {stale}"]
        elif not path.is_file():
            status = "missing"
        else:
            try:
                if path.stat().st_size > MAX_FILE_BYTES:
                    raise AgendaError(f"Dosya çok büyük (en fazla {MAX_FILE_BYTES // 1024} KB)")
                text = path.read_text(encoding="utf-8-sig")
                items, errors, broken = parse_file(text)
            except (AgendaError, OSError, UnicodeDecodeError) as exc:
                status, errors = "error", [f"Dosya okunamadı: {exc}"]
        with self.svc.db.tx() as c:
            c.execute(
                "INSERT INTO calendar_sources(project_id, path, status, errors_json, item_count, scanned_at)"
                " VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(project_id) DO UPDATE SET path=excluded.path,"
                " status=excluded.status, errors_json=excluded.errors_json, item_count=excluded.item_count,"
                " scanned_at=excluded.scanned_at",
                (project_id, str(path), status, json.dumps(errors, ensure_ascii=False), len(items), now))
            if status == "error":
                return {"status": status, "items": 0, "errors": errors}  # bozuk dosya: mevcut kayıtlara dokunma
            present = {i["ext_id"] for i in items} | broken
            for i in items:
                c.execute(
                    "INSERT INTO calendar_items(project_id, source, ext_id, title, description, kind, due_date,"
                    " deadline, condition_tr, deps_json, file_status, file_added, file_closed, file_result,"
                    " file_code, file_mode, file_prompt, file_user_step, source_path, in_file, created_by, created_at,"
                    " updated_at, last_seen_at)"
                    " VALUES (?, 'file', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 'dosya', ?, ?, ?)"
                    " ON CONFLICT(project_id, source, ext_id) DO UPDATE SET title=excluded.title,"
                    " description=excluded.description, kind=excluded.kind, due_date=excluded.due_date,"
                    " deadline=excluded.deadline, condition_tr=excluded.condition_tr, deps_json=excluded.deps_json,"
                    " file_status=excluded.file_status, file_added=excluded.file_added,"
                    " file_closed=excluded.file_closed, file_result=excluded.file_result,"
                    " file_code=excluded.file_code, file_mode=excluded.file_mode, file_prompt=excluded.file_prompt,"
                    " file_user_step=excluded.file_user_step, source_path=excluded.source_path, in_file=1,"
                    " last_seen_at=excluded.last_seen_at,"
                    " updated_at=CASE WHEN calendar_items.title IS excluded.title"
                    "  AND calendar_items.due_date IS excluded.due_date"
                    "  AND calendar_items.file_status IS excluded.file_status"
                    "  AND calendar_items.in_file=1 THEN calendar_items.updated_at ELSE excluded.updated_at END",
                    (project_id, i["ext_id"], i["title"], i["description"], i["kind"], i["due_date"], i["deadline"],
                     i["condition_tr"], json.dumps(i["deps"], ensure_ascii=False), i["file_status"],
                     i["file_added"], i["file_closed"], i["file_result"], i["file_code"], i["file_mode"],
                     i["file_prompt"], i["file_user_step"],
                     str(path), now, now, now))
            for r in c.execute("SELECT id, ext_id FROM calendar_items WHERE project_id=? AND source='file'"
                               " AND in_file=1", (project_id,)).fetchall():
                if r["ext_id"] not in present:
                    c.execute("UPDATE calendar_items SET in_file=0, updated_at=? WHERE id=?", (now, r["id"]))
        return {"status": status, "items": len(items), "errors": errors}

    # --- okuma -------------------------------------------------------------------------------
    def _row(self, r: dict[str, Any], today: date) -> dict[str, Any]:
        mode, mode_source = mode_decision(r)
        valid = _claude_valid(r)
        waiting = bool(valid and r.get("claude_verdict") == "kullanici")
        owner = owner_of(mode, r["kind"], user_step=r.get("file_user_step"), waiting=waiting)
        e = effective(r, today, waits_condition=mode == "yok")
        run = ({"id": r["run_id"], "status": r["run_status"], "review_state": r["run_review"]}
               if r.get("run_id") else None)
        return {
            "owner": owner, "user_step": r.get("file_user_step"),
            "mode": mode, "mode_source": mode_source, "prompt_hint": r.get("file_prompt"), "claude_run": run,
            # Faz 51: "Görevi yap" yalnız zamanı gelmiş, açık, bir projeye bağlı kod işi ya da canlı kontrolde.
            "claude_ready": bool(mode != "yok" and r["project_id"] is not None and e["group"] in ("overdue", "today")),
            # Faz 77: Claude'un son sonucu (dosyada tarih değiştiyse gösterilmez). "kullanici" = kullanıcının yapması
            # gereken bir şey var; toplu başlatma bu maddeyi göndermez ("Görevi yap" ile tek tek yine denenebilir).
            "claude_verdict": r.get("claude_verdict") if valid else None,
            "claude_note": r.get("claude_note") if valid else None,
            "claude_next": r.get("claude_next") if valid else None,
            "claude_at": r.get("claude_at") if valid else None,
            "claude_waiting": waiting,
            "id": r["id"], "project_id": r["project_id"], "project_name": r.get("project_name"),
            "source": r["source"], "ext_id": r["ext_id"], "title": r["title"], "description": r["description"],
            "kind": r["kind"], "due_date": r["due_date"], "deadline": r["deadline"], "condition": r["condition_tr"],
            "deps": json.loads(r["deps_json"] or "[]"), "file_status": r["file_status"],
            "file_added": r["file_added"], "file_closed": r["file_closed"], "result": r["file_result"],
            "source_path": r["source_path"], "in_file": bool(r["in_file"]),
            "override_status": r["override_status"], "override_due": r["override_due"],
            "override_note": r["override_note"], "override_at": r["override_at"],
            "created_at": r["created_at"], "updated_at": r["updated_at"], **e,
        }

    def _all(self, today: date, project_id: int | None = None) -> list[dict[str, Any]]:
        sql = _ITEM_SQL + " WHERE (p.id IS NULL OR p.status != 'archived')"
        params: list[Any] = []
        if project_id is not None:
            sql += " AND i.project_id=?"
            params.append(project_id)
        member, member_ids = project_filter("i.project_id", visible_projects(self.svc.db))  # Faz 42: proje üyeliği
        if member:
            sql += f" AND {member}"
            params.extend(member_ids)
        return [self._row(r, today) for r in self.svc.db.query(sql, params)]

    def list(self, *, project_id: int | None = None, status: str = "all", date_from: str | None = None,
             date_to: str | None = None) -> dict[str, Any]:
        today = tr_today()
        rows = self._all(today, project_id)
        # Sayımlar her zaman tüm projelerden; süzgeçsiz listede aynı satırlar yeniden okunmaz.
        counts = self._counts(today, rows if project_id is None else None)
        if status == "open":
            rows = [r for r in rows if r["status"] == "bekliyor"]
        elif status == "closed":
            rows = [r for r in rows if r["status"] != "bekliyor"]
        if date_from:
            rows = [r for r in rows if r["due"] and r["due"] >= date_from]
        if date_to:
            rows = [r for r in rows if r["due"] and r["due"] <= date_to]
        rows.sort(key=lambda r: (r["due"] or "9999", r["project_name"] or "", r["title"]))
        member, member_ids = project_filter("s.project_id", visible_projects(self.svc.db), allow_null=False)
        sources = self.svc.db.query(
            "SELECT s.project_id, p.name AS project_name, s.path, s.status, s.errors_json, s.item_count,"  # noqa: S608
            " s.scanned_at FROM calendar_sources s JOIN projects p ON p.id=s.project_id"
            f" WHERE p.status != 'archived'{' AND ' + member if member else ''} ORDER BY p.name COLLATE TR",
            member_ids)
        for s in sources:
            s["errors"] = json.loads(s.pop("errors_json") or "[]")
        return {"today": today.isoformat(), "items": rows, "sources": sources, "counts": counts}

    def _counts(self, today: date, rows: list[dict[str, Any]] | None = None) -> dict[str, int]:
        rows = self._all(today) if rows is None else rows
        groups = [r["group"] for r in rows]
        return {"overdue": groups.count("overdue"), "today": groups.count("today"), "week": groups.count("week"),
                "conditional": groups.count("conditional")}

    def summary(self) -> dict[str, Any]:
        today = tr_today()
        rows = self._all(today)
        due = [r for r in rows if r["group"] in ("overdue", "today")]
        due.sort(key=lambda r: (r["due"] or "", r["title"]))
        return {"today": today.isoformat(), "counts": self._counts(today, rows), "due": due[:20]}

    def get(self, item_id: int) -> dict[str, Any]:
        r = self.svc.db.one(_ITEM_SQL + " WHERE i.id=?", (item_id,))
        if r is None or not can_see(self.svc.db, r["project_id"]):  # Faz 42: proje üyeliği
            raise AgendaError("Takvim maddesi bulunamadı")
        return self._row(r, tr_today())

    def set_mode(self, item_id: int, mode: str | None, *, actor: str = "kullanici") -> dict[str, Any]:
        """Faz 51b: kullanıcı maddeyi Claude'un nasıl yapacağını düzeltir (kod / kontrol / yok; None = tahmine dön).
        Dosyada "claude" ya da "kod": true yazılıysa dosya kazanır; PCC dosyaya yazmaz."""
        if mode is not None and mode not in MODES:
            raise AgendaError("Kip geçersiz")
        item = self.get(item_id)
        row = self.svc.db.one("SELECT file_mode, file_code FROM calendar_items WHERE id=?", (item_id,)) or {}
        # Faz 97: dosyadaki "yok" eski anlamıyla ("dış panel") yazılmış olabilir; yalnız kod/kontrol/panel kilitlidir.
        if (row.get("file_mode") or "yok") != "yok" or row.get("file_code") == 1:
            raise AgendaError("Bu maddeyi Claude'un nasıl yapacağı proje dosyasında ('claude'/'kod' alanı) yazılı;"
                              " DevKubbe'den değiştirilemez")
        with self.svc.db.tx() as c:
            c.execute("UPDATE calendar_items SET override_mode=?, updated_at=? WHERE id=?", (mode, now_iso(), item_id))
        labels = {None: "tahmine döndürüldü", "kod": "kod işi", "kontrol": "canlı kontrol",
                  "panel": "Yönetim Chrome işi", "yok": "Claude işi değil"}
        self.svc.audit.record("calendar.mode", f"Takvim maddesi {labels[mode]}: {item['title']}", actor_type="user",
                              actor=actor, entity_type="calendar_item", entity_id=item_id,
                              project_id=item["project_id"], details={"mode": mode})
        return self.get(item_id)

    def apply_claude_run(self, run_id: int) -> dict[str, int]:
        """Faz 77: biten takvim oturumunun `[SONUÇ]` satırlarını maddelere işler. Yalnız o çalışmaya verilen
        maddeler; satırı olmayan madde değişmez (bir sonraki toplu başlatmada yeniden gönderilir)."""
        run = self.svc.db.one("SELECT id, project_id, status, result_tr, calendar_item_ids_json FROM claude_fix_runs"
                              " WHERE id=?", (run_id,))
        if run is None or run["status"] != "tamam":
            return {}
        ids = [int(x) for x in json.loads(run["calendar_item_ids_json"] or "[]")]
        if not ids:
            return {}
        # Daha yeni bir çalışmanın sonucu (ya da kullanıcının yeniden açtığı madde) eski sonuçla ezilmez; aynı
        # çalışma ikinci kez işlenmez (geriye dönük işleme, `apply_recent_claude_runs`).
        rows = self.svc.db.query(
            f"SELECT id, ext_id, due_date FROM calendar_items WHERE id IN ({','.join('?' * len(ids))})"  # noqa: S608
            " AND (claude_run_id IS NULL OR claude_run_id < ?)", [*ids, run_id])
        by_ext = {r["ext_id"]: r for r in rows}
        found = parse_claude_results(run["result_tr"], list(by_ext), tr_today())
        if not found:
            return {}
        now = now_iso()
        counts: dict[str, int] = {}
        with self.svc.db.tx() as c:
            for ext_id, res in found.items():
                row = by_ext[ext_id]
                c.execute("UPDATE calendar_items SET claude_verdict=?, claude_note=?, claude_next=?, claude_due_for=?,"
                          " claude_run_id=?, claude_at=?, updated_at=? WHERE id=?",
                          (res["verdict"], res["note"], res["next"], row["due_date"], run_id, now, now, row["id"]))
                counts[res["verdict"]] = counts.get(res["verdict"], 0) + 1
        self.svc.audit.record("calendar.claude_result", f"Takvim: Claude sonucu {len(found)} maddeye işlendi",
                              actor_type="system", actor="claude-duzeltme", project_id=run["project_id"],
                              entity_type="claude_fix_run", entity_id=run_id, details=counts)
        return counts

    def apply_recent_claude_runs(self, days: int = 14) -> int:
        """Faz 77: son günlerde biten takvim çalışmalarının sonucunu (bu sürümden önce bitenler dahil) işler; her
        takvim taramasında çalışır, `apply_claude_run` aynı sonucu ikinci kez yazmaz. Dönüş: işlenen madde sayısı."""
        since = (tr_today() - timedelta(days=days)).isoformat()
        n = 0
        for r in self.svc.db.query("SELECT id FROM claude_fix_runs WHERE kind='calendar' AND status='tamam'"
                                   " AND finished_at >= ? ORDER BY id", (since,)):
            n += sum(self.apply_claude_run(int(r["id"])).values())
        return n

    def resync_project(self, project_id: int) -> None:
        """Faz 51: Claude çalışması bitince maddenin dosyada kapanıp kapanmadığı hemen görünsün."""
        for p in self._projects():
            if p["id"] == project_id:
                self.sync_project(project_id, Path(p["repo"]), stale=p.get("snapshot_error"))

    # --- değiştirme (yalnız PCC veritabanı; proje dosyasına yazılmaz) ---------------------------
    def create(self, data: dict[str, Any], *, actor: str = "kullanici") -> dict[str, Any]:
        errs: list[str] = []
        title = _text(data.get("title"), "baslik", errs, "Madde", required=True, limit=300)
        kind = data.get("kind") or "kontrol"
        if kind not in KINDS:
            errs.append("Madde: tür geçersiz")
        due = _date(data.get("due_date"), "tarih", errs, "Madde")
        deadline = _date(data.get("deadline"), "son_tarih", errs, "Madde")
        condition = _text(data.get("condition"), "kosul", errs, "Madde")
        if due is None and condition is None and not errs:
            errs.append("Madde: tarih ya da koşul gerekli")
        if due and deadline and deadline < due:
            errs.append("Madde: son tarih başlangıç tarihinden önce olamaz")
        project_id = data.get("project_id")
        if project_id is not None and self.svc.db.one("SELECT id FROM projects WHERE id=?", (project_id,)) is None:
            errs.append("Madde: proje bulunamadı")
        if errs:
            raise AgendaError("; ".join(errs))
        now = now_iso()
        with self.svc.db.tx() as c:
            item_id = int(c.execute(
                "INSERT INTO calendar_items(project_id, source, ext_id, title, description, kind, due_date, deadline,"
                " condition_tr, created_by, created_at, updated_at) VALUES (?, 'pcc', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (project_id, f"pcc-{secrets.token_hex(6)}", title, _text(data.get("description"), "aciklama", errs,
                 "Madde"), kind, due, deadline, condition, resolve_actor(actor), now, now)).lastrowid or 0)
        self.svc.audit.record("calendar.create", f"Takvime madde eklendi: {title}", actor_type="user", actor=actor,
                              entity_type="calendar_item", entity_id=item_id, project_id=project_id,
                              details={"due_date": due, "deadline": deadline, "kind": kind})
        return self.get(item_id)

    def set_status(self, item_id: int, status: str, *, note: str | None = None,
                   actor: str = "kullanici") -> dict[str, Any]:
        item = self.get(item_id)
        if status not in ("yapildi", "iptal", "bekliyor"):
            raise AgendaError("Durum geçersiz")
        if item["closed_by"] == "file":
            raise AgendaError("Bu madde proje dosyasında kapatılmış; DevKubbe'den değiştirilemez")
        with self.svc.db.tx() as c:
            c.execute("UPDATE calendar_items SET override_status=?, override_note=?, override_at=?, updated_at=?"
                      " WHERE id=?", (None if status == "bekliyor" else status, note, now_iso(), now_iso(), item_id))
            if status == "bekliyor":
                # Yeniden açılan madde Claude'un eski "yapıldı"/erteleme kararını taşımaz.
                c.execute("UPDATE calendar_items SET claude_verdict=NULL, claude_next=NULL WHERE id=?", (item_id,))
        labels = {"yapildi": "yapıldı", "iptal": "iptal edildi", "bekliyor": "yeniden açıldı"}
        self.svc.audit.record("calendar.status", f"Takvim maddesi {labels[status]}: {item['title']}",
                              actor_type="user", actor=actor, entity_type="calendar_item", entity_id=item_id,
                              project_id=item["project_id"], details={"status": status, "note": note})
        return self.get(item_id)

    def postpone(self, item_id: int, due_date: str, *, note: str | None = None,
                 actor: str = "kullanici") -> dict[str, Any]:
        item = self.get(item_id)
        errs: list[str] = []
        new_due = _date(due_date, "tarih", errs, "Erteleme")
        if errs or new_due is None:
            raise AgendaError("; ".join(errs) or "Erteleme: yeni tarih gerekli")
        if item["status"] != "bekliyor":
            raise AgendaError("Kapanmış madde ertelenemez")
        with self.svc.db.tx() as c:
            c.execute("UPDATE calendar_items SET override_due=?, override_note=?, override_at=?, updated_at=?"
                      " WHERE id=?", (new_due, note, now_iso(), now_iso(), item_id))
        self.svc.audit.record("calendar.postpone", f"Takvim maddesi {new_due} tarihine ertelendi: {item['title']}",
                              actor_type="user", actor=actor, entity_type="calendar_item", entity_id=item_id,
                              project_id=item["project_id"],
                              details={"from": item["due"], "to": new_due, "note": note})
        return self.get(item_id)

    # --- hatırlatma --------------------------------------------------------------------------
    def remind(self) -> dict[str, int]:
        today = tr_today()
        tomorrow = (today + timedelta(days=1)).isoformat()
        day = today.isoformat()
        sent = {"due": 0, "upcoming": 0}
        for r in self._all(today):
            # Koşul bekleyen madde her gün "vadesi geldi" bildirimi açmaz (Faz 86: bildirim gürültüsü).
            if r["status"] != "bekliyor" or r["due"] is None or r["group"] == "conditional":
                continue
            who = r["project_name"] or "Genel"
            if r["due"] <= day:
                late = r["late"]
                nid = self.svc.notifications.create(
                    "calendar.due",
                    f"{who}: {r['title']}" + (" — gecikti" if late else " — vadesi geldi"),
                    severity="warning" if late else "info",
                    body_tr=(f"Son tarih: {_tr_day(r['deadline'])}" if r["deadline"]
                             else f"Tarih: {_tr_day(r['due'])}"),
                    project_id=r["project_id"], entity_type="calendar_item", entity_id=r["id"],
                    dedupe_key=f"calendar.due:{r['id']}:{day}", dedupe_hours=24)
                sent["due"] += nid is not None
            elif r["due"] == tomorrow:
                nid = self.svc.notifications.create(
                    "calendar.upcoming", f"{who}: yarın — {r['title']}", severity="info",
                    project_id=r["project_id"], entity_type="calendar_item", entity_id=r["id"],
                    dedupe_key=f"calendar.upcoming:{r['id']}:{day}", dedupe_hours=24)
                sent["upcoming"] += nid is not None
        return sent


_MONTHS_TR = ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım",
              "Aralık")


def _tr_day(iso_day: str) -> str:
    """'2026-10-21' → '21 Ekim 2026' (bildirim metni; arayüzdeki tarih biçimiyle aynı)."""
    try:
        d = date.fromisoformat(iso_day)
    except ValueError:
        return iso_day
    return f"{d.day} {_MONTHS_TR[d.month - 1]} {d.year}"


def scan_job(ctx: JobContext) -> dict[str, Any]:
    svc = ctx.svc
    ctx.progress(0.2, "Takvim dosyaları okunuyor", force=True)
    res = svc.agenda.sync_all()
    res["claude_results"] = svc.agenda.apply_recent_claude_runs()
    res["reminders"] = svc.agenda.remind()
    return res
