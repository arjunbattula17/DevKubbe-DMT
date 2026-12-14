# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Play Console sayfa ayrıştırıcıları (Faz 48b) — saf fonksiyonlar, Chrome'suz test edilir.

Google Play'in resmi API'si "incelemede / reddedildi / politika ihlali" bilgisini vermiyor. PCC bunu Play Console
sayfalarından (ortak Chrome profili, `appstore/console.py`) OKUR; burada yalnız sayfadan alınan metin, bağlantı ve
tablo satırları yorumlanır. Seçiciler sınıf adına değil metne/role dayanır (Türkçe ve İngilizce arayüz).

Kural 6: tanınmayan durum "Bilinmeyen durum" olur, asla "yayında" sayılmaz; politika sayfası tanınmazsa sonuç
`measured=False` döner ("okunmadı") — açık bir "sorun yok" ifadesi görülmeden "sorun yok" denmez.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any
from urllib.parse import urlsplit

# (Türkçe ad, ton, bildirim önemi ya da None) — ton: ok / wait / bad / neutral (Faz 48 ile aynı)
CONSOLE_STATES: dict[str, tuple[str, str, str | None]] = {
    "published": ("Yayında", "ok", "success"),
    "ready_to_publish": ("Onaylandı — yayınlanmaya hazır", "ok", "success"),
    "in_review": ("İncelemede", "wait", "info"),
    "update_in_review": ("Güncelleme incelemede", "wait", "info"),
    "rejected": ("Reddedildi", "bad", "error"),
    "update_rejected": ("Güncelleme reddedildi", "bad", "error"),
    "suspended": ("Askıya alındı", "bad", "critical"),
    "removed": ("Google tarafından kaldırıldı", "bad", "error"),
    "unpublished": ("Yayından kaldırıldı (sizin tarafınızdan)", "neutral", "warning"),
    "draft": ("Taslak", "neutral", None),
    "not_published": ("Henüz yayınlanmadı", "neutral", None),
    "testing": ("Yalnız test sürümünde", "neutral", None),
    "inactive": ("Etkin değil", "neutral", None),
    "unknown": ("Bilinmeyen durum", "neutral", None),
}
BAD_STATES = frozenset(k for k, v in CONSOLE_STATES.items() if v[1] == "bad")

ISSUE_SEVERITIES = ("error", "warning", "info", "resolved", "unknown")
ISSUE_STATUS_TR = {
    "suspended": "Askıya alındı", "removed": "Kaldırıldı", "rejected": "Reddedildi",
    "action_required": "İşlem gerekli", "warning": "Uyarı", "in_review": "İnceleniyor", "resolved": "Çözüldü",
}


def describe_console(code: str | None) -> dict[str, Any]:
    if code is None:
        return {"status_tr": "Okunmadı", "tone": "neutral", "notify": None}
    name, tone, notify = CONSOLE_STATES.get(code, CONSOLE_STATES["unknown"])
    return {"status_tr": name, "tone": tone, "notify": notify}


# --- metin sadeleştirme ------------------------------------------------------------------------------------------
def fold(text: str | None) -> str:
    """Karşılaştırma için: küçük harf, Türkçe/İngilizce i harflerinin hepsi 'i', boşluklar tek. Python'un
    "İ".lower() sonucu birleşik nokta içerdiği için önce elle çevrilir."""
    s = str(text or "").replace("İ", "i").replace("I", "i").lower().replace("ı", "i").replace("\u0307", "")
    return re.sub(r"\s+", " ", s).strip()


def _rx(*alts: str) -> re.Pattern[str]:
    return re.compile("|".join(alts))


# Uygulama listesindeki / genel durum metinleri. Sıra önemlidir: daha ağır ve daha özel olan önce.
_APP_STATUS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("suspended", _rx(r"askiya alindi", r"\bsuspended\b")),
    ("unpublished", _rx(r"yayindan kaldirildi", r"\bunpublished\b")),
    ("removed", _rx(r"\bkaldirildi\b", r"\bremoved\b")),
    ("update_rejected", _rx(r"güncelleme reddedildi", r"update rejected")),
    ("rejected", _rx(r"\breddedildi\b", r"\brejected\b")),
    ("update_in_review", _rx(r"güncelleme incelemede", r"update (?:is )?in review", r"changes in review",
                             r"değişiklikler incelemede", r"incelemedeki değişiklikler")),
    ("in_review", _rx(r"\bincelemede\b", r"\binceleniyor\b", r"inceleme bekleniyor", r"\bin review\b",
                      r"pending review", r"under review")),
    ("ready_to_publish", _rx(r"yayinlanmaya hazir", r"ready to publish", r"ready for publishing")),
    ("draft", _rx(r"\btaslak\b", r"\bdraft\b")),
    ("not_published", _rx(r"yayinlanmadi", r"yayinlanmamiş", r"not published", r"never published")),
    ("inactive", _rx(r"etkin değil", r"\binactive\b")),
    ("published", _rx(r"\byayinda\b", r"\byayinlandi\b", r"\bpublished\b", r"\blive\b", r"\büretim\b",
                      r"\bproduction\b")),
    ("testing", _rx(r"kapali test", r"açik test", r"dahili test", r"closed testing", r"open testing",
                    r"internal testing")),
)


def classify_app_status(text: str | None) -> str | None:
    """Uygulama listesi satırındaki durum. Hiçbir durum sözcüğü yoksa None (okunmadı); "bilinmeyen" değil, çünkü
    satırda durum hiç gösterilmemiş olabilir."""
    t = fold(text)
    if not t:
        return None
    for code, rx in _APP_STATUS:
        if rx.search(t):
            return code
    return None


# --- tarih ------------------------------------------------------------------------------------------------------
_MONTHS = {
    "ocak": 1, "oca": 1, "şubat": 2, "şub": 2, "mart": 3, "mar": 3, "nisan": 4, "nis": 4, "mayis": 5, "may": 5,
    "haziran": 6, "haz": 6, "temmuz": 7, "tem": 7, "ağustos": 8, "ağu": 8, "eylül": 9, "eyl": 9, "ekim": 10,
    "eki": 10, "kasim": 11, "kas": 11, "aralik": 12, "ara": 12,
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "april": 4, "apr": 4, "june": 6, "jun": 6,
    "july": 7, "jul": 7, "august": 8, "aug": 8, "september": 9, "sept": 9, "sep": 9, "october": 10, "oct": 10,
    "november": 11, "nov": 11, "december": 12, "dec": 12,
}
_MONTH_RX = "|".join(sorted((re.escape(m) for m in _MONTHS), key=len, reverse=True))
_DATE_RXS = (
    (re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"), "ymd"),
    (re.compile(r"\b(\d{1,2})[./](\d{1,2})[./](\d{4})\b"), "dmy"),
    (re.compile(rf"\b(\d{{1,2}})\s+({_MONTH_RX})\.?\s+(\d{{4}})\b"), "d_mon_y"),
    (re.compile(rf"\b({_MONTH_RX})\.?\s+(\d{{1,2}}),?\s+(\d{{4}})\b"), "mon_d_y"),
)


def parse_date(text: str | None) -> str | None:
    """'15 Kasım 2026', '15 Kas 2026', 'Nov 15, 2026', '15.11.2026', '2026-11-15' → '2026-11-15'."""
    t = fold(text)
    for rx, kind in _DATE_RXS:
        m = rx.search(t)
        if not m:
            continue
        try:
            if kind == "ymd":
                y, mo, d = int(m[1]), int(m[2]), int(m[3])
            elif kind == "dmy":
                d, mo, y = int(m[1]), int(m[2]), int(m[3])
            elif kind == "d_mon_y":
                d, mo, y = int(m[1]), _MONTHS[m[2]], int(m[3])
            else:
                mo, d, y = _MONTHS[m[1]], int(m[2]), int(m[3])
            return date(y, mo, d).isoformat()
        except (ValueError, KeyError):
            continue
    return None


# --- sayfa durumu (giriş / yetki) ---------------------------------------------------------------------------------
_NO_ACCESS = _rx(r"erişiminiz yok", r"izniniz yok", r"don't have access", r"do not have access",
                 r"not have permission", r"you need permission", r"erişim izniniz bulunmuyor")
_SIGNUP = _rx(r"geliştirici hesabi oluşturun", r"create (?:a )?developer account", r"geliştirici hesabi oluştur")


def page_state(url: str | None, text: str | None) -> str:
    """'giris' (Google'a giriş yok), 'yetki' (hesapta Play Console erişimi yok) ya da 'tamam'."""
    parts = urlsplit(str(url or ""))
    host, path = parts.netloc.lower(), parts.path.lower()
    if host.startswith("accounts.") or "servicelogin" in path:
        return "giris"
    if "/console/about" in path or "/console/signup" in path or "/signup" in path:
        return "yetki" if _SIGNUP.search(fold(text)) else "giris"
    t = fold(text)
    if _NO_ACCESS.search(t):
        return "yetki"
    return "tamam"


# --- uygulama listesi ------------------------------------------------------------------------------------------
_APP_HREF = re.compile(r"/console(?:/u/(\d+))?/developers/(\d+)/app/(\d+)(?:/|$|\?)")
_DEV_HREF = re.compile(r"/console(?:/u/(\d+))?/developers/(\d+)(?:/|$|\?)")


def parse_console_url(url: str | None) -> dict[str, Any] | None:
    """Play Console uygulama adresi → {'account', 'developer_id', 'app_id'} (yalnız play.google.com)."""
    parts = urlsplit(str(url or "").strip())
    if parts.scheme != "https" or parts.netloc.lower() != "play.google.com":
        return None
    m = _APP_HREF.search(parts.path + "/")
    if not m:
        return None
    return {"account": int(m[1]) if m[1] else 0, "developer_id": m[2], "app_id": m[3]}


def developer_ids(links: list[dict[str, Any]]) -> list[str]:
    """Sayfadaki bağlantılardan geliştirici hesabı kimlikleri (sıra korunur)."""
    out: list[str] = []
    for link in links or []:
        m = _DEV_HREF.search(urlsplit(str(link.get("href") or "")).path + "/")
        if m and m[2] not in out:
            out.append(m[2])
    return out


def _has_package(text: str, package: str) -> bool:
    return re.search(rf"(?<![\w.]){re.escape(package)}(?![\w.])", text) is not None


def parse_app_list(links: list[dict[str, Any]], packages: list[str]) -> dict[str, dict[str, Any]]:
    """Uygulama listesi sayfası: her paket adı için Play Console kimlikleri ve satırdaki durum. Bağlantının
    kendisi ya da bulunduğu satır paket adını içermelidir (ad benzerliği yetmez)."""
    found: dict[str, dict[str, Any]] = {}
    for link in links or []:
        m = _APP_HREF.search(urlsplit(str(link.get("href") or "")).path + "/")
        if not m:
            continue
        row = str(link.get("row") or "")
        hay = f"{link.get('text') or ''}\n{row}"
        for pkg in packages:
            if pkg in found or not _has_package(hay, pkg):
                continue
            status_text = _status_line(row.replace(pkg, " "))
            found[pkg] = {"developer_id": m[2], "app_id": m[3],
                          "app_status": classify_app_status(row.replace(pkg, " ")), "app_status_text": status_text}
    return found


def _status_line(row: str) -> str | None:
    """Satırda durum sözcüğü geçen parçalar (ham metin, ör. "Üretim · Yayınlandı"); arayüzde Play Console'un kendi
    ifadesi olarak gösterilir."""
    parts = [p.strip() for p in re.split(r"[\t\n]+", row) if p.strip() and classify_app_status(p)]
    return " · ".join(dict.fromkeys(parts))[:200] or None


# --- yayın özeti (Publishing overview) ---------------------------------------------------------------------------
_PUB_PAGE = _rx(r"yayin özeti", r"yayinlama özeti", r"publishing overview", r"yönetilen yayin", r"managed publishing")
_PUB_SECTIONS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("not_sent", _rx(r"^(?:henüz )?incelemeye gönderilmemiş değişiklikler", r"^changes not (?:yet )?sent for review")),
    ("in_review", _rx(r"^incelemedeki değişiklikler", r"^incelemede olan değişiklikler", r"^changes in review")),
    ("ready", _rx(r"^yayinlanmaya hazir değişiklikler", r"^changes ready to publish", r"^onaylanan değişiklikler",
                  r"^approved changes")),
    ("rejected", _rx(r"^reddedilen değişiklikler", r"^rejected changes")),
)
_NO_CHANGES = _rx(r"^(?:incelemede |yayinlanmaya hazir )?değişiklik yok\b", r"^no changes\b",
                  r"^(?:there are )?no changes (?:in review|ready|to publish)")
_REJECT_LINE = _rx(r"^(?:uygulama |güncelleme |sürüm |değişiklikler |uygulamaniz |güncellemeniz )?reddedildi\b",
                   r"\b(?:update|app|release|changes?|submission)(?: was| were| has been| have been)? rejected\b",
                   r"^rejected$", r"\breddedildi$")
_NOISE = _rx(r"^(?:daha fazla bilgi|learn more|ayrintilar|details|göster|view|show|gizle|hide|yardim|help)$",
             r"^(?:bu değişiklikler|bu değişikliklerin|these changes|değişiklikleriniz|your changes)\b")
_MAX_LINES = 10


def _lines(text: str | None) -> list[str]:
    return [ln.strip() for ln in str(text or "").splitlines() if ln.strip()]


def parse_publishing(text: str | None) -> dict[str, Any]:
    """Yayın özeti sayfası: incelemedeki / yayınlanmaya hazır / gönderilmemiş / reddedilen değişiklik satırları.
    `measured` yalnız sayfa tanındıysa (başlık ya da bölüm başlığı görüldüyse) True."""
    sections: dict[str, list[str]] = {k: [] for k, _ in _PUB_SECTIONS}
    rejected: list[str] = []
    seen_heading = False
    current: str | None = None
    for ln in _lines(text):
        f = fold(ln)
        heading = next((k for k, rx in _PUB_SECTIONS if rx.search(f)), None)
        if heading:
            current, seen_heading = heading, True
            continue
        if _NO_CHANGES.search(f):
            current = None
            seen_heading = True
            continue
        if _REJECT_LINE.search(f) and len(rejected) < 5:
            rejected.append(ln[:300])
        if current and not _NOISE.search(f) and len(sections[current]) < _MAX_LINES:
            sections[current].append(ln[:300])
    measured = seen_heading or bool(_PUB_PAGE.search(fold(text)))
    if sections["rejected"] and not rejected:
        rejected = sections["rejected"][:5]
    return {"measured": measured, "in_review": sections["in_review"], "ready": sections["ready"],
            "not_sent": sections["not_sent"], "rejected": rejected}


def decide_status(app_status: str | None, publishing: dict[str, Any] | None) -> str | None:
    """Uygulama listesindeki durum + yayın özeti → tek durum kodu. İkisi de okunamadıysa None (okunmadı)."""
    pub = publishing if publishing and publishing.get("measured") else None
    live = app_status in ("published", "update_in_review", "update_rejected", "ready_to_publish")
    if pub and pub.get("rejected"):
        return "update_rejected" if live else "rejected"
    if app_status in ("suspended", "removed", "rejected", "update_rejected"):
        return app_status
    if pub and pub.get("in_review"):
        return "update_in_review" if app_status in ("published", "update_in_review") else "in_review"
    if pub and pub.get("ready"):
        return "ready_to_publish"
    if app_status is None:
        return "unknown" if pub else None
    return app_status


# --- politika durumu (Policy status) -----------------------------------------------------------------------------
_POLICY_PAGE = _rx(r"politika durumu", r"policy status", r"politika sorunlari", r"policy issues",
                   r"politika ve programlar", r"policy and programs")
_POLICY_NONE = _rx(r"politika sorun\w* (?:yok|bulunmuyor)", r"herhangi bir (?:politika )?sorun\w* (?:yok|bulunmuyor)",
                   r"\bno (?:policy )?issues\b", r"(?:don't|do not) have any (?:policy )?issues",
                   r"there are no (?:policy )?issues", r"sorun bulunamadi")
_ISSUE_STATUS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    ("resolved", "resolved", _rx(r"\bçözüldü\b", r"\bresolved\b", r"\bkapatildi\b", r"\bclosed\b",
                                 r"işlem gerekmiyor", r"no action (?:is )?(?:needed|required)")),
    ("suspended", "error", _rx(r"askiya alindi", r"\bsuspended\b")),
    ("removed", "error", _rx(r"\bkaldirildi\b", r"\bremoved\b")),
    ("rejected", "error", _rx(r"\breddedildi\b", r"\brejected\b")),
    ("action_required", "warning", _rx(r"işlem gerekli", r"işlem yapmaniz gerekiyor", r"harekete geçin",
                                       r"action required", r"needs attention", r"dikkat gerekiyor")),
    ("warning", "warning", _rx(r"\buyari\b", r"\bwarning\b")),
    ("in_review", "info", _rx(r"\binceleniyor\b", r"\bincelemede\b", r"\bin review\b", r"under review",
                              r"\bitiraz\b", r"\bappeal\b")),
)
_DEADLINE_HEAD = _rx(r"son tarih", r"\bdeadline\b", r"\bdue\b", r"tarihine kadar", r"\buntil\b")
_TITLE_HEAD = _rx(r"\bsorun\b", r"\bissue\b", r"\bpolitika\b", r"\bpolicy\b", r"\bkonu\b")
_STATUS_HEAD = _rx(r"\bdurum\b", r"\bstatus\b")


def issue_status(text: str | None) -> tuple[str | None, str]:
    """(durum kodu, önem). Tanınmayan durum (None, 'unknown') — "sorun yok" sayılmaz."""
    t = fold(text)
    for code, severity, rx in _ISSUE_STATUS:
        if rx.search(t):
            return code, severity
    return None, "unknown"


def issue_key(title: str) -> str:
    return fold(title)[:200]


def _columns(header: list[str]) -> dict[str, int]:
    cols: dict[str, int] = {}
    for i, cell in enumerate(header):
        f = fold(cell)
        if "deadline" not in cols and _DEADLINE_HEAD.search(f):
            cols["deadline"] = i
        elif "status" not in cols and _STATUS_HEAD.search(f):
            cols["status"] = i
        elif "title" not in cols and _TITLE_HEAD.search(f):
            cols["title"] = i
    return cols


def _issue_from_row(row: dict[str, Any], cols: dict[str, int]) -> dict[str, Any] | None:
    text = str(row.get("text") or "")
    cells = [str(c).strip() for c in row.get("cells") or [] if str(c).strip()]
    if not cells:
        cells = [c.strip() for c in re.split(r"[\t\n]+", text) if c.strip()]
    if not cells or _POLICY_NONE.search(fold(text)):
        return None
    aligned = bool(cols) and max(cols.values()) < len(cells)
    if aligned and "status" in cols:
        status_text: str | None = cells[cols["status"]]
        code, severity = issue_status(status_text)
    else:
        # Durum hücresi bilinmiyorsa: durum sözcüğü geçen ilk hücre (yoksa satırın tamamına bakılır).
        status_text = next((c for c in cells if issue_status(c)[0] is not None), None)
        code, severity = issue_status(status_text if status_text is not None else text)
    deadline_text = cells[cols["deadline"]] if aligned and "deadline" in cols else None
    if deadline_text is None:
        # Önce "son tarih / deadline" yazan hücre, yoksa (birden çok hücre varsa) tarih içeren ilk hücre.
        dated = [c for c in cells if parse_date(c)]
        deadline_text = next((c for c in dated if _DEADLINE_HEAD.search(fold(c))), None)
        if deadline_text is None and len(cells) > 1 and dated:
            deadline_text = dated[0]
    deadline = parse_date(deadline_text) if deadline_text else None
    if aligned and "title" in cols:
        title = cells[cols["title"]]
    else:
        title = next((c for c in cells if issue_status(c)[0] is None and not parse_date(c) and len(c) > 3),
                     cells[0])
    if code is None and deadline is None and len(cells) < 2:
        return None  # durum, tarih ve ikinci hücre yoksa sorun satırı değil (gezinme vb.)
    skip = {title, deadline_text, status_text}
    detail = " · ".join(c for c in cells if c not in skip and issue_status(c)[0] is None)[:500] or None
    return {"key": issue_key(title), "title": title[:300], "status_code": code,
            "status_tr": ISSUE_STATUS_TR.get(code or "", "Bilinmiyor"), "status_text": status_text,
            "severity": severity, "deadline": deadline, "deadline_text": deadline_text, "detail": detail}


def parse_policy(text: str | None, rows: list[dict[str, Any]] | None) -> dict[str, Any]:
    """Politika durumu sayfası. Dönen {'measured', 'issues', 'none_text'}: `issues` boşsa ve `measured` True ise
    sayfa açıkça "sorun yok" demiştir; sayfa tanınmazsa `measured=False` (okunmadı)."""
    rows = rows or []
    header = next((r for r in rows if r.get("header")), None)
    cols = _columns([str(c) for c in (header or {}).get("cells") or []])
    issues: list[dict[str, Any]] = []
    seen: set[str] = set()
    for r in rows:
        if r.get("header"):
            continue
        it = _issue_from_row(r, cols)
        if it is None or not it["key"] or it["key"] in seen:
            continue
        seen.add(it["key"])
        issues.append(it)
    t = fold(text)
    none_match = _POLICY_NONE.search(t)
    if issues:
        return {"measured": True, "issues": issues[:100], "none_text": None}
    if none_match:
        return {"measured": True, "issues": [], "none_text": none_match.group(0)}
    return {"measured": False, "issues": [], "none_text": None,
            "reason": "Politika durumu sayfası tanınmadı" if _POLICY_PAGE.search(t) else "Sayfa okunamadı"}
